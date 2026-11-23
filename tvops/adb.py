"""传输层：ADB 连接、命令执行、自动重连。

设计约束：
- 只用标准库
- 每次 shell 调用都可指定超时，避免电视待机时挂死
- adb server 被回收 / 设备掉线时，自动重连一次再重试
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import List, Optional, Tuple

DEFAULT_PORT = 5555

# 这些错误说明连接已断，需要重连后重试
_RETRY_HINTS = (
    "device not found",
    "device offline",
    "daemon not running",
    "cannot connect",
    "connection reset",
    "no such device",
)


class AdbError(RuntimeError):
    pass


class Adb:
    """一个极简 ADB 客户端。"""

    def __init__(self, adb_path: Optional[str] = None, serial: Optional[str] = None,
                 timeout: int = 25):
        self.adb_path = adb_path or os.environ.get("TVOPS_ADB") or shutil.which("adb") or "adb"
        self.serial = serial
        self.timeout = timeout

    # ---------- 基础 ----------

    def _exec(self, args: List[str], timeout: Optional[int] = None,
              binary: bool = False) -> Tuple[int, bytes]:
        cmd = [self.adb_path] + args
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT if not binary else subprocess.PIPE,
                timeout=timeout or self.timeout,
            )
            return proc.returncode, proc.stdout or b""
        except FileNotFoundError:
            raise AdbError(
                "找不到 adb。请安装 Android platform-tools，或设置环境变量 TVOPS_ADB 指向 adb 可执行文件。"
            )
        except subprocess.TimeoutExpired:
            return 124, b"[timeout]"

    def _text(self, args: List[str], timeout: Optional[int] = None) -> str:
        _, out = self._exec(args, timeout)
        return out.decode("utf-8", "replace").replace("\r", "")

    # ---------- 连接 ----------

    def devices(self) -> List[str]:
        out = self._text(["devices"])
        found = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                found.append(parts[0])
        return found

    def connect(self, host: str, port: int = DEFAULT_PORT, timeout: int = 12) -> str:
        target = host if ":" in host else f"{host}:{port}"
        out = self._text(["connect", target], timeout=timeout).strip()
        low = out.lower()
        if "[timeout]" in low or not out:
            raise AdbError(
                f"连接 {target} 超时。常见原因：电视已关机或待机断网、"
                f"电视未开启「网络/ADB 调试」、或与电脑不在同一网段。\n"
                f"  排查：ping {host}  然后  adb connect {target}"
            )
        if "connected" not in low:
            if "refused" in low or "unable" in low:
                raise AdbError(
                    f"{target} 拒绝连接：端口 {port} 没开。请在电视上开启 ADB 调试后重试。"
                )
            raise AdbError(f"连接失败：{out}")
        self.serial = target
        return target

    def ensure(self) -> bool:
        """确保 serial 可用；不可用时尝试重连一次。"""
        if self.serial and self.serial in self.devices():
            return True
        if not self.serial:
            devs = self.devices()
            if devs:
                self.serial = devs[0]
                return True
            return False
        try:
            self.connect(self.serial, timeout=8)
            return self.serial in self.devices()
        except AdbError:
            return False

    def _restart_server(self) -> None:
        self._exec(["kill-server"], timeout=15)
        time.sleep(0.5)
        self._exec(["start-server"], timeout=15)
        time.sleep(0.8)

    # ---------- 执行 ----------

    def shell(self, cmd: str, timeout: Optional[int] = None, retry: bool = True) -> str:
        args = ["-s", self.serial, "shell", cmd] if self.serial else ["shell", cmd]
        code, out = self._exec(args, timeout)
        text = out.decode("utf-8", "replace").replace("\r", "")
        if retry and any(h in text.lower() for h in _RETRY_HINTS):
            self._restart_server()
            if self.serial:
                try:
                    self.connect(self.serial)
                except AdbError:
                    pass
            args = ["-s", self.serial, "shell", cmd] if self.serial else ["shell", cmd]
            _, out = self._exec(args, timeout)
            text = out.decode("utf-8", "replace").replace("\r", "")
        return text.strip()

    def shell_lines(self, cmd: str, timeout: Optional[int] = None) -> List[str]:
        return [l for l in self.shell(cmd, timeout).splitlines() if l.strip()]

    def reboot(self, wait: bool = False, max_wait: int = 180) -> None:
        if self.serial:
            self._exec(["-s", self.serial, "reboot"], timeout=20)
        else:
            self._exec(["reboot"], timeout=20)
        if not wait:
            return
        time.sleep(8)
        deadline = time.time() + max_wait
        while time.time() < deadline:
            self._restart_server()
            if self.serial:
                try:
                    self.connect(self.serial)
                except AdbError:
                    pass
            if self.serial in self.devices() and self.shell("getprop sys.boot_completed", 15) == "1":
                return
            time.sleep(5)

    # ---------- 文件 ----------

    def install(self, apk_path: str, replace: bool = True,
                grant: bool = True, timeout: int = 240) -> Tuple[bool, str]:
        """安装 APK。返回 (是否成功, 原始输出)。"""
        args = ["-s", self.serial, "install"]
        if replace:
            args.append("-r")
        if grant:
            args.append("-g")
        args.append(apk_path)
        code, out = self._exec(args, timeout)
        text = out.decode("utf-8", "replace").replace("\r", "").strip()
        return ("Success" in text), text

    def pull(self, remote: str, local: str, timeout: int = 60) -> bool:
        code, _ = self._exec(["-s", self.serial, "pull", remote, local], timeout)
        return code == 0

    def push(self, local: str, remote: str, timeout: int = 60) -> bool:
        code, _ = self._exec(["-s", self.serial, "push", local, remote], timeout)
        return code == 0

    def screencap(self, timeout: int = 40) -> Optional[bytes]:
        """返回 PNG 字节；失败返回 None。"""
        args = ["-s", self.serial, "exec-out", "screencap", "-p"] if self.serial else ["exec-out", "screencap", "-p"]
        code, out = self._exec(args, timeout, binary=True)
        if code == 0 and out[:4] == b"\x89PNG":
            return out
        return None

    # ---------- 便捷 ----------

    def prop(self, name: str) -> str:
        return self.shell(f"getprop {name}", 15)

    def package_path(self, pkg: str) -> str:
        out = self.shell(f"pm path {pkg}", 20)
        for line in out.splitlines():
            if line.startswith("package:"):
                return line[len("package:"):].strip()
        return ""

    def describe(self) -> str:
        return f"adb={self.adb_path} serial={self.serial or '(未连接)'}"

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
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


@dataclass
class AdbDevice:
    """一行 `adb devices -l` 的信息。state 保留原始值，便于解释。"""

    serial: str
    state: str
    model: str = ""

    @property
    def online(self) -> bool:
        return self.state == "device"


# 每种状态给一句可执行的话。查了两轮线上问题：80% 的"连不上"是没点授权弹窗。
STATE_ADVICE = {
    "unauthorized": "电视上弹了「允许调试」但没点。用遥控器选「允许」（勾选「一律允许」更省事）；"
                    "没弹窗就关掉再打开一次 ADB 调试。",
    "offline": "连接在但设备不响应。关掉再打开电视的 ADB 调试；仍不行就 adb kill-server 后重连。",
    "no permissions": "这台电脑的 ADB 密钥不被信任。删掉 ~/.android/adbkey 后重连会重新弹窗。",
    "connecting": "还在握手，等几秒再试。",
    "recovery": "当前在 recovery 模式，普通命令不可用。",
    "sideload": "当前在 sideload 模式，普通命令不可用。",
    "bootloader": "当前在 bootloader/fastboot 模式。",
    "authorizing": "正在等待授权确认，看电视屏幕。",
}


def parse_devices(text: str) -> List[AdbDevice]:
    """解析 `adb devices -l`。忽略 daemon banner 与表头，保留原始状态。"""
    out: List[AdbDevice] = []
    for raw in (text or "").replace("\r", "").splitlines():
        line = raw.strip()
        if not line or line.startswith("*") or line.startswith("List of devices"):
            continue
        low = line.lower()
        if low.startswith(("adb server", "daemon ", "error:", "cannot ")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state == "no" and len(parts) > 2 and parts[2] == "permissions":
            state = "no permissions"
        model = next((p[6:] for p in parts[2:] if p.startswith("model:")), "")
        out.append(AdbDevice(serial, state, model))
    return out


def describe_state(dev: AdbDevice) -> str:
    tip = STATE_ADVICE.get(dev.state, "")
    name = f" {dev.model}" if dev.model else ""
    return f"{dev.serial}  [{dev.state}]{name}" + (f"\n     → {tip}" if tip else "")

class Adb:
    """一个极简 ADB 客户端。"""

    def __init__(self, adb_path: Optional[str] = None, serial: Optional[str] = None,
                 timeout: int = 25):
        self.adb_path = adb_path or os.environ.get("AIRTV_ADB") or shutil.which("adb") or "adb"
        self.serial = serial
        self.timeout = timeout

    # ---------- 基础 ----------

    def argv(self, *rest: str) -> List[str]:
        """拼 adb 参数：有 serial 才加 -s，避免 None 混进列表。"""
        return (["-s", self.serial] + list(rest)) if self.serial else list(rest)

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
        except FileNotFoundError as e:
            raise AdbError(
                "找不到 adb。请安装 Android platform-tools，或设置环境变量 AIRTV_ADB 指向 adb 可执行文件。"
            ) from e
        except subprocess.TimeoutExpired:
            return 124, b"[timeout]"

    def _text(self, args: List[str], timeout: Optional[int] = None) -> str:
        _, out = self._exec(args, timeout)
        return out.decode("utf-8", "replace").replace("\r", "")

    # ---------- 连接 ----------

    def detailed_devices(self) -> List[AdbDevice]:
        return parse_devices(self._text(["devices", "-l"], 20))

    def devices(self) -> List[str]:
        """只在线的序列号。要状态（offline/unauthorized）用 detailed_devices()。"""
        return [d.serial for d in self.detailed_devices() if d.online]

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
        """确保有可用设备；失败时抛 AdbError 并说明原因（不再只回 False）。

        三种典型失败分开报：
          · 指定 serial 但它是 offline/unauthorized  → 说清该按哪里
          · 多台在线未指定 serial                    → 列出设备要求 --serial
          · 一台都没有                               → 给三步排查
        """
        devs = self.detailed_devices()

        if self.serial:
            if any(d.serial == self.serial and d.online for d in devs):
                return True
            try:
                self.connect(self.serial, timeout=8)
            except AdbError:
                pass
            devs = self.detailed_devices()
            if any(d.serial == self.serial and d.online for d in devs):
                return True
            mine = [d for d in devs if d.serial == self.serial]
            if mine:
                raise AdbError(f"设备 {self.serial} 当前不可用：\n  " + describe_state(mine[0]))
            raise AdbError(self._no_device_message(devs))

        online = [d for d in devs if d.online]
        if len(online) == 1:
            self.serial = online[0].serial
            return True
        if len(online) > 1:
            raise AdbError("检测到多台设备，请用 --serial 指定：\n" +
                           "\n".join("  " + describe_state(d) for d in online))
        raise AdbError(self._no_device_message(devs))

    def ensure_connected(self) -> None:
        """兼容旧调用：连不上就抛。reskin 的重启复验依赖它。"""
        if not self.ensure():
            raise AdbError(self._no_device_message(self.detailed_devices()))

    @staticmethod
    def _no_device_message(devs: List[AdbDevice]) -> str:
        if devs:
            return ("没有在线设备，但检测到：\n" +
                    "\n".join("  " + describe_state(d) for d in devs) +
                    "\n  处理完重试：airtv doctor；不熟悉 ADB 看 airtv adb-guide")
        return ("没有可用设备。按顺序确认：\n"
                "  1) 电视已开机，且与电脑在同一网段（ping 得通）\n"
                "  2) 电视「网络/ADB 调试」已开启\n"
                "  3) airtv connect <电视IP>（IP 在 设置 → 网络）\n"
                "  卡在哪一步：airtv adb-guide")

    def wait_for_device(self, timeout: int = 120) -> bool:
        """等设备重新出现（重启后）。用 adb 原生 wait-for-device，不反复重启 server。"""
        args = (["-s", self.serial, "wait-for-device"] if self.serial
                else ["wait-for-device"])
        code, _ = self._exec(args, max(5, timeout))
        return code == 0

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
        return [line for line in self.shell(cmd, timeout).splitlines() if line.strip()]

    def reboot(self, wait: bool = False, max_wait: int = 180) -> None:
        args = ["-s", self.serial, "reboot"] if self.serial else ["reboot"]
        self._exec(args, timeout=20)
        if not wait:
            return
        time.sleep(5)
        deadline = time.time() + max_wait
        while time.time() < deadline:
            left = min(30, max(5, int(deadline - time.time())))
            if self.wait_for_device(left) and self.shell("getprop sys.boot_completed", 15) == "1":
                return
            time.sleep(3)
        raise AdbError(f"重启后 {max_wait}s 内没能重新连上。确认电视已开机且在同一网络。")

    # ---------- 文件 ----------

    def install(self, apk_path: str, replace: bool = True,
                grant: bool = True, timeout: int = 240) -> Tuple[bool, str]:
        """安装 APK。返回 (是否成功, 原始输出)。"""
        args = self.argv("install")
        if replace:
            args.append("-r")
        if grant:
            args.append("-g")
        args.append(apk_path)
        code, out = self._exec(args, timeout)
        text = out.decode("utf-8", "replace").replace("\r", "").strip()
        return ("Success" in text), text

    def pull(self, remote: str, local: str, timeout: int = 300) -> bool:
        code, _ = self._exec(self.argv("pull", remote, local), timeout)
        return code == 0

    def push(self, local: str, remote: str, timeout: int = 300) -> bool:
        code, _ = self._exec(self.argv("push", local, remote), timeout)
        return code == 0

    def screencap(self, timeout: int = 40) -> Optional[bytes]:
        """返回 PNG 字节；失败返回 None。"""
        args = ["-s", self.serial, "exec-out", "screencap", "-p"] if self.serial else ["exec-out", "screencap", "-p"]
        code, out = self._exec(args, timeout, binary=True)
        if code != 0 or not out:
            return None
        # 部分固件（小米电视 Android 6）会在 PNG 前打 "argc: 2"，不能只看首 4 字节
        idx = out.find(b"\x89PNG")
        return out[idx:] if idx >= 0 else None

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

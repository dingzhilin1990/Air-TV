"""侦察层：只采集事实，不做判断。"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from .adb import Adb
from .model import DeviceProfile, PackageEntry
from .risk import Classifier

_PKG_LINE = re.compile(r"^package:(?P<path>[^=]+)=(?P<name>\S+)$")

def probe(adb: Adb, launcher_hint: str = "") -> DeviceProfile:
    """读取设备指纹。一次 shell 批量取，避免多次往返。"""
    raw = adb.shell(
        "getprop ro.product.model; getprop ro.product.brand; "
        "getprop ro.build.version.release; getprop ro.build.version.sdk; "
        "getprop ro.build.display.id",
        20,
    )
    parts = raw.splitlines()
    while len(parts) < 5:
        parts.append("")
    sdk_txt = parts[3].strip()
    return DeviceProfile(
        serial=adb.serial or "",
        model=parts[0].strip(),
        brand=parts[1].strip(),
        android=parts[2].strip(),
        sdk=int(sdk_txt) if sdk_txt.isdigit() else 0,
        build=parts[4].strip(),
        launcher=launcher_hint or detect_launcher(adb),
    )

def detect_launcher(adb: Adb) -> str:
    out = adb.shell("dumpsys window windows | grep mCurrentFocus", 20)
    m = re.search(r"u0\s+([a-zA-Z0-9_.]+)/", out)
    if m:
        return m.group(1)
    # 退而求其次：找 HOME intent 的 resolver
    out = adb.shell("cmd package resolve-activity --brief -a android.intent.action.MAIN "
                    "-c android.intent.category.HOME", 20)
    for line in reversed(out.splitlines()):
        if "/" in line and not line.startswith("priority"):
            return line.strip().split("/")[0]
    return ""

def list_packages(adb: Adb) -> Dict[str, Tuple[str, bool]]:
    """返回 {包名: (路径, 是否为 /data/app 升级副本)}。"""
    result: Dict[str, Tuple[str, bool]] = {}
    out = adb.shell("pm list packages -f", 40)
    for line in out.splitlines():
        m = _PKG_LINE.match(line.strip())
        if not m:
            continue
        path = m.group("path")
        name = m.group("name")
        result[name] = (path, path.startswith("/data/app"))

    # 已对用户卸载但系统仍保留的
    out = adb.shell("pm list packages -u", 40)
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("package:"):
            name = line[len("package:"):]
            if name not in result:
                result[name] = ("", False)
    return result

def build_entries(adb: Adb, profile: Optional[dict], classifier: Classifier,
                  purposes: Optional[Dict[str, str]] = None) -> List[PackageEntry]:
    purposes = purposes or {}
    entries: List[PackageEntry] = []
    for name, (path, updated) in sorted(list_packages(adb).items()):
        purpose = purposes.get(name, "")
        risk, reason, source = classifier.classify(name, purpose)
        entries.append(PackageEntry(
            name=name,
            path=path,
            installed=bool(path),
            updated=updated,
            purpose=purpose,
            risk=risk,
            reason=reason,
            source=source,
        ))
    return entries

FOCUS_CMD = "dumpsys window windows | grep mCurrentFocus"
BOOT_CMD = "getprop sys.boot_completed"
ADB_ENABLED_CMD = "settings get global adb_enabled"
PROXY_CMD = "settings get global http_proxy"


def current_focus(adb: Adb, timeout: int = 20) -> str:
    """前台窗口行。各厂商都认 `dumpsys window windows`，别处不要再拼一遍。"""
    return adb.shell(FOCUS_CMD, timeout).strip()


def boot_completed(adb: Adb, timeout: int = 15) -> bool:
    return adb.shell(BOOT_CMD, timeout).strip() == "1"


def installed_packages(adb: Adb, timeout: int = 60) -> set:
    """当前安装的包名集合（只读一次 `pm list packages`）。"""
    out = adb.shell("pm list packages", timeout)
    return {line.split(":", 1)[1].strip()
            for line in out.splitlines() if line.startswith("package:")}


def adb_enabled(adb: Adb, timeout: int = 20) -> str:
    return adb.shell(ADB_ENABLED_CMD, timeout).strip()


def http_proxy(adb: Adb, timeout: int = 20) -> str:
    return adb.shell(PROXY_CMD, timeout).strip()


def ad_props(adb: Adb) -> Dict[str, str]:
    """抓所有和广告/开机相关的系统属性。"""
    keys = [
        "ro.letv.ado", "ro.letv.ado.date", "ro.letv.ado.from",
        "boot.letv.desktop.ad", "boot.letv.ad.playinfo", "boot.video.finish",
        "persist.letv.ado.off", "persist.stv.ad.off", "persist.stv.bootad.off",
        "persist.tv.ad.disable", "persist.admanager.flag",
    ]
    cmd = "; ".join(f"echo {k}=$(getprop {k})" for k in keys)
    out = adb.shell(cmd, 20)
    props: Dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()
    return props

def running(adb: Adb, pattern: str = "") -> List[str]:
    out = adb.shell("ps", 20)
    lines = out.splitlines()
    if not pattern:
        return lines
    low = pattern.lower()
    return [line for line in lines if low in line.lower()]

def log_grep(adb: Adb, pattern: str, tail: int = 300, timeout: int = 40) -> List[str]:
    safe = pattern.replace("'", "")
    out = adb.shell(f"logcat -d -t {tail} | grep -iE '{safe}'", timeout)
    return [line for line in out.splitlines() if line.strip()]

def code_path(adb: Adb, pkg: str) -> str:
    """从 dumpsys 取系统分区 codePath（pm path 对已卸载包返回空）。"""
    out = adb.shell(f"dumpsys package {pkg} | grep 'codePath=/system'", 25)
    for line in out.splitlines():
        if "codePath=" in line:
            return line.split("codePath=", 1)[1].strip()
    out = adb.shell(f"dumpsys package {pkg} | grep -m1 'codePath='", 25)
    for line in out.splitlines():
        if "codePath=" in line:
            return line.split("codePath=", 1)[1].strip()
    return ""

def system_apk(adb: Adb, pkg: str) -> str:
    cp = code_path(adb, pkg)
    if not cp:
        return ""
    out = adb.shell(f"ls {cp}/*.apk 2>/dev/null | head -1", 20)
    return out.strip().splitlines()[0] if out.strip() else ""

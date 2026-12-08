from __future__ import annotations

import datetime
import json
import os
from typing import Dict, List, Optional, Set

from . import recon
from .adb import Adb
from .model import DeviceProfile, PackageEntry


def disabled_packages(adb: Adb) -> Set[str]:
    """当前被禁用的包集合。`pm list packages -d` 从 Android 4.4 起可用。"""
    out: str = adb.shell("pm list packages -d", 60)
    result: Set[str] = set()
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("package:"):
            result.add(line.split(":", 1)[1].strip())
    return result

def _dir(out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    return out_dir

def _mirror(local_path: str, adb: Adb) -> bool:
    try:
        adb.shell("mkdir -p /sdcard/.airtv", 20)
        return adb.push(local_path, "/sdcard/.airtv/" + os.path.basename(local_path))
    except Exception:
        return False

def create(adb: Adb, profile: DeviceProfile, entries: List[PackageEntry],
           out_dir: str = ".airtv", mirror: bool = False) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    sid = f"{stamp}-{profile.slug()[:16] or 'device'}"
    data = {
        "id": sid,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "device": profile.to_dict(),
        "packages": [
            {"name": e.name, "path": e.path, "installed": e.installed,
             "updated": e.updated, "risk": e.risk, "purpose": e.purpose}
            for e in entries
        ],
    }
    path = os.path.join(_dir(out_dir), f"snapshot-{sid}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    if mirror:
        _mirror(path, adb)
    return path

def list_all(out_dir: str = ".airtv") -> List[Dict]:
    out: List[Dict] = []
    if not os.path.isdir(out_dir):
        return out
    for fn in sorted(os.listdir(out_dir)):
        if fn.startswith("snapshot-") and fn.endswith(".json"):
            try:
                with open(os.path.join(out_dir, fn), encoding="utf-8") as f:
                    d = json.load(f)
                out.append({"id": d.get("id", fn), "created_at": d.get("created_at", ""),
                            "device": d.get("device", {}), "path": os.path.join(out_dir, fn),
                            "count": len(d.get("packages", []))})
            except (OSError, ValueError):
                continue
    return out

def latest_path(out_dir: str = ".airtv") -> str:
    items = list_all(out_dir)
    return items[-1]["path"] if items else ""

def load(path: str) -> Dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def preview(adb: Adb, snapshot: Dict, only: Optional[List[str]] = None,
            disabled: Optional[Set[str]] = None) -> List[Dict]:
    rows: List[Dict] = []
    targets = snapshot.get("packages", [])
    if only:
        wanted = set(only)
        targets = [t for t in targets if t["name"] in wanted]
    if disabled is None:
        disabled = disabled_packages(adb)

    for item in targets:
        pkg = item["name"]
        now = adb.package_path(pkg)
        is_disabled = pkg in disabled
        snap_installed = bool(item.get("installed"))
        if not snap_installed and not now:
            action = "还原（恢复为已安装）"
        elif not snap_installed and is_disabled:
            action = "启用（pm enable，一步）"
        elif not snap_installed and now:
            action = "跳过（已是安装状态）"
        elif snap_installed and not now:
            action = "装回（快照记录为已安装，当前缺失）"
        else:
            action = "跳过（已是快照状态）"
        rows.append({
            "package": pkg,
            "snapshot": "已安装" if snap_installed else "已卸载",
            "current": ("已禁用" if is_disabled else ("已安装" if now else "未安装")),
            "action": action,
            "path": now,
        })
    return rows

def restore(adb: Adb, snapshot: Dict, only: Optional[List[str]] = None,
            dry_run: bool = False, logger=print) -> Dict[str, str]:
    results: Dict[str, str] = {}
    targets = snapshot.get("packages", [])
    if only:
        wanted = set(only)
        targets = [t for t in targets if t["name"] in wanted]

    disabled = disabled_packages(adb)

    for item in targets:
        pkg = item["name"]
        now = adb.package_path(pkg)

        # A. 只是被禁用：一步启用，不碰 APK
        if now and pkg in disabled:
            if dry_run:
                results[pkg] = "[dry-run] 将执行 pm enable，无副本风险"
                logger(f"  📋 {pkg}: {results[pkg]}")
                continue
            out = adb.shell(f"pm enable {pkg}", 45)
            still = pkg in disabled_packages(adb)
            results[pkg] = "已启用" if not still else f"启用失败: {out.splitlines()[0][:60]}"
            logger(f"  {'✅' if not still else '❌'} {pkg}: {results[pkg]}")
            continue

        # B. 当前还装着就不用还原
        if now:
            results[pkg] = "已安装，跳过"
            continue

        apk = recon.system_apk(adb, pkg)
        if not apk:
            results[pkg] = "找不到系统分区 APK"
            logger(f"  ⚠️ {pkg}: {results[pkg]}")
            continue

        if dry_run:
            results[pkg] = f"[dry-run] 将执行 pm install -r --user 0 {apk} 然后 pm uninstall {pkg}"
            logger(f"  📋 {pkg}: {results[pkg]}")
            continue

        r1 = adb.shell(f"pm install -r --user 0 {apk}", 60)
        if "Success" not in r1:
            results[pkg] = f"装回失败: {r1.splitlines()[0][:80] if r1 else '无输出'}"
            logger(f"  ❌ {pkg}: {results[pkg]}")
            continue

        # 第二步：删副本，回系统原版
        if apk.startswith("/system"):
            adb.shell(f"pm uninstall {pkg}", 45)

        final = adb.package_path(pkg)
        results[pkg] = "已还原" if final else "装回后仍无路径"
        logger(f"  ✅ {pkg}: {results[pkg]} -> {final or '无'}")

    return results

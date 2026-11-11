"""快照与还原。

还原必须两步（见 docs/SAFETY.md 第 4 节）：
    ① pm install -r --user 0 <系统APK>   装回
    ② pm uninstall <pkg>                 删掉刚生成的 /data/app 副本
少了第 ② 步，副本缺 oat/lib，会崩溃循环。
"""
from __future__ import annotations

import datetime
import json
import os
from typing import Dict, List, Optional

from . import recon
from .adb import Adb
from .model import DeviceProfile, PackageEntry


def _dir(out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def create(adb: Adb, profile: DeviceProfile, entries: List[PackageEntry],
           out_dir: str = ".tvops") -> str:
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
    return path


def list_all(out_dir: str = ".tvops") -> List[Dict]:
    out = []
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


def latest_path(out_dir: str = ".tvops") -> str:
    items = list_all(out_dir)
    return items[-1]["path"] if items else ""


def load(path: str) -> Dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def restore(adb: Adb, snapshot: Dict, only: Optional[List[str]] = None,
            dry_run: bool = False, logger=print) -> Dict[str, str]:
    """按快照还原。返回 {包名: 结果}。"""
    results: Dict[str, str] = {}
    targets = snapshot.get("packages", [])
    if only:
        wanted = set(only)
        targets = [t for t in targets if t["name"] in wanted]

    for item in targets:
        pkg = item["name"]
        # 当前还装着就不用还原
        now = adb.package_path(pkg)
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

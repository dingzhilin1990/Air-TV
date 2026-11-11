"""Guard：期望状态 vs 实际状态，检测厂商静默回推。

现有项目都没有这层。核心场景：
    清理时记下"这些包应该是卸载状态"，之后定期比对；
    发现被装回 → 定位是谁装的 → 按策略重清或告警。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from . import recon
from .adb import Adb

# 回推常见日志关键词
PUSHBACK_PATTERNS = (
    "PatchUpdate", "patchupdate", "mPackageName", "package_url",
    "ApkUpgrade", "silent install", "静默安装", "AdManager-", "upgrade/backend",
)


def expected_disabled(snapshot: Dict) -> List[str]:
    return [p["name"] for p in snapshot.get("packages", []) if not p.get("installed")]


def diff(adb: Adb, snapshot: Dict) -> List[Dict]:
    """返回漂移列表。state 取值：
    ok            仍是卸载状态
    came_back     被装回来了
    updated_copy  被装回且落在 /data/app（典型回推特征）
    """
    out: List[Dict] = []
    for pkg in expected_disabled(snapshot):
        path = adb.package_path(pkg)
        if not path:
            out.append({"package": pkg, "state": "ok", "path": ""})
        else:
            state = "updated_copy" if path.startswith("/data/app") else "came_back"
            out.append({"package": pkg, "state": state, "path": path})
    return out


def drift_only(drifts: List[Dict]) -> List[Dict]:
    return [d for d in drifts if d["state"] != "ok"]


def explain(adb: Adb, pkg: str, tail: int = 600) -> Dict[str, Optional[str]]:
    """从 logcat 里找"谁把它装回来的"证据。"""
    info: Dict[str, Optional[str]] = {
        "package": pkg, "actor": None, "url": None, "url_ip": None, "raw": None,
    }
    logs = recon.log_grep(adb, "|".join(PUSHBACK_PATTERNS), tail, timeout=45)
    for line in logs:
        if pkg in line:
            info["raw"] = line[:300]
            if not info["actor"]:
                m = re.search(r"\s([a-z0-9_.]+)\s*:\s*\[", line)
                if m:
                    info["actor"] = m.group(1)
                else:
                    m2 = re.search(r"([a-z][a-z0-9_]*\.[a-z0-9_.]+)\s", line)
                    if m2:
                        info["actor"] = m2.group(1)
        if "package_url" in line and not info["url"]:
            m = re.search(r'"(https?://[^"]+)"', line)
            if m:
                info["url"] = m.group(1)
        if "package_url_ip" in line and not info["url_ip"]:
            m = re.search(r'"(https?://[0-9.]+[^"]*)"', line)
            if m:
                info["url_ip"] = m.group(1)
    return info


def heal(adb: Adb, packages: List[str], logger=print) -> Dict[str, str]:
    """重清：先删 /data/app 副本，再对 user0 卸载。"""
    results: Dict[str, str] = {}
    for pkg in packages:
        r1 = adb.shell(f"pm uninstall {pkg}", 45)          # 删升级副本（若有）
        r2 = adb.shell(f"pm uninstall --user 0 {pkg}", 45)
        ok = "Success" in r2 or "not installed" in r2.lower()
        results[pkg] = "已重清" if ok else f"失败: {r2[:80]}"
        logger(f"  {'✅' if ok else '❌'} {pkg}: {results[pkg]}")
    return results


def report(drifts: List[Dict]) -> str:
    bad = drift_only(drifts)
    if not bad:
        return f"✅ 未发现回推（检查 {len(drifts)} 个包，全部保持卸载状态）"
    lines = [f"⚠️  发现 {len(bad)} 个包被装回："]
    for d in bad:
        tag = "（/data/app 升级副本，典型静默回推）" if d["state"] == "updated_copy" else ""
        lines.append(f"  {d['package']}{tag}")
        if d["path"]:
            lines.append(f"     {d['path']}")
    lines.append("\n处置：tvops guard --heal   或   tvops guard --explain <包名>")
    return "\n".join(lines)

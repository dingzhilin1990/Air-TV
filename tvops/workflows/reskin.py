"""reskin 流程：换桌面并验收。

顺序固定（顺序错会变砖）：
    记录原 Home → 前置检查 → 下载校验 → 安装 → 反查包名 → 设 Home → 三层验收
    任何一步失败 → 回滚原 Home
"""
from __future__ import annotations

from typing import Dict, List, Optional

from .. import recon
from ..adapters.launcher import GenericLauncher, all_specs, get_spec
from ..model import Check


def current_home(adb) -> str:
    """当前默认 Home 的组件名。取不到返回空。"""
    out = adb.shell(
        "cmd package resolve-activity --brief -a android.intent.action.MAIN "
        "-c android.intent.category.HOME", 25)
    for line in out.splitlines():
        line = line.strip()
        if "/" in line and not line.startswith(("priority", "Starting", "No ")):
            return line
    # Android 6 兜底：从 focused app 推断
    focus = adb.shell("dumpsys window windows | grep mCurrentFocus", 20)
    import re
    m = re.search(r"u0\s+([a-zA-Z0-9_.]+/[a-zA-Z0-9_.$]+)", focus)
    return m.group(1) if m else ""


def render_list(kind: str = "", logger=print) -> None:
    specs = all_specs(kind=kind)
    if not specs:
        logger("注册表为空：检查 profiles/launchers.json")
        return

    launchers = [s for s in specs if s.type == "launcher"]
    helpers = [s for s in specs if s.type == "helper"]

    logger("可用桌面（%d 个）" % len(launchers))
    logger("")
    logger("%-16s %-22s %-10s %-8s %s" % ("key", "名称", "包名", "最低SDK", "变体"))
    logger("-" * 88)
    for s in launchers:
        variants = "/".join(s.variants.keys())
        pkg = s.package or "(安装后反查)"
        logger("%-16s %-22s %-10s %-8s %s" % (s.key, s.name, pkg, s.min_sdk, variants))
        if s.notes:
            logger("%-16s   └ %s" % ("", s.notes[:96]))

    if helpers:
        logger("")
        logger("辅助工具（非桌面，%d 个）" % len(helpers))
        for s in helpers:
            logger("  %-18s %s" % (s.key, s.notes[:90]))

    logger("")
    logger("用法：tvops reskin install --launcher <key> [--variant guard] [--dry-run]")


def run(adb, key: str, variant: str = "", dry_run: bool = False,
        local_apk: str = "", cache_dir: str = ".tvops/cache",
        logger=print) -> Dict:
    result: Dict = {"launcher": key, "ok": False, "steps": [], "package": "",
                    "original_home": "", "checks": [], "error": ""}

    spec = get_spec(key)
    if not spec:
        result["error"] = "注册表里没有 %s。先运行 tvops reskin list" % key
        logger("❌ " + result["error"])
        return result
    if spec.type != "launcher":
        result["error"] = "%s 是辅助工具，不是桌面。用 tvops adb-guide 了解用法" % key
        logger("❌ " + result["error"])
        return result

    adp = GenericLauncher(spec)
    variant = variant or spec.default_variant()
    sdk = 0
    try:
        prof = recon.probe(adb)
        sdk = prof.sdk
        result["device"] = prof.to_dict()
    except Exception:
        pass

    # 0. 记录原 Home（必须在任何改动前）
    original = current_home(adb)
    result["original_home"] = original
    logger("原桌面: %s" % (original or "未识别"))

    # 1. 前置检查
    prereq = adp.check_prereq(sdk, variant)
    for c in prereq:
        logger("  %s %s — %s" % ("✅" if c.passed else ("❌" if c.hard else "⚠️"), c.name, c.detail))
    if any(c.hard and not c.passed for c in prereq):
        result["error"] = "前置检查未通过"
        result["checks"] = [c.to_dict() for c in prereq]
        return result

    if dry_run:
        logger("")
        logger("[dry-run] 将执行：")
        logger("  1. 下载并校验 APK（变体 %s）" % variant)
        logger("  2. adb install -r -g <apk>")
        logger("  3. 反查包名（安装前后 diff）")
        logger("  4. cmd package set-home-activity <pkg>/<activity>")
        logger("  5. 三层验收：L1 已安装 / L2 已接管前台 / L3 默认桌面")
        logger("  6. 任一步失败 → 恢复原桌面 %s" % (original or "(未记录，将无法自动回滚)"))
        result["ok"] = True
        result["dry_run"] = True
        return result

    # 2. 下载校验
    apk, msg = adp.fetch(cache_dir, variant, local_apk, logger)
    logger("  APK: %s" % msg)
    if not apk:
        result["error"] = msg
        return result

    # 3. 安装
    ok, pkg, msg = adp.install(adb, apk, logger)
    logger("  %s %s" % ("✅" if ok else "❌", msg))
    if not ok:
        result["error"] = msg
        return result
    result["package"] = pkg

    # 4. 设 Home
    ok_home, msg_home = adp.set_home(adb, pkg, sdk)
    logger("  %s %s" % ("✅" if ok_home else "⚠️", msg_home))

    # 5. 验收
    checks: List[Check] = adp.verify(adb, pkg, original)
    result["checks"] = [c.to_dict() for c in checks]
    for c in checks:
        logger("  %s %s — %s" % ("✅" if c.passed else ("❌" if c.hard else "⚠️"), c.name, c.detail))

    hard_fail = [c for c in checks if c.hard and not c.passed]
    if hard_fail and original:
        logger("  ⚠️ 硬指标失败，回滚原桌面…")
        rb_ok, rb_msg = adp.rollback(adb, original)
        logger("     %s %s" % ("✅" if rb_ok else "❌", rb_msg))
        result["error"] = "验收失败已回滚"
        return result

    result["ok"] = not hard_fail
    if not ok_home:
        logger("")
        logger("⚠️ 未能自动设 Home。请在电视上按主页键，选择「%s」并「始终」。" % spec.name)
    return result

"""reskin 流程：换桌面并验收。

顺序固定（顺序错会变砖）：
    记录原 Home → 前置检查（含板卡/网络归属）→ 下载校验 → 安装 → 签名核对
    → 反查包名 → 设 Home → 三层验收 + Home 归属复核 →（可选）重启复验
    任何一步失败 → 回滚原 Home

几条来自 CleanYourTV 实战的硬规则：
  · 原桌面只在新桌面**被确认接管 Home 之后**才允许禁用（本工具不替你禁用）
  · CVTE 板卡必须重启一次，确认 Home 和 ADB 都回来，再继续别的
  · Google TV 上 setupwraith 若持有已保存的 Wi-Fi，禁用它会同时失去 Wi-Fi 和 ADB
"""
from __future__ import annotations

import re
import time
from typing import Dict, List, Optional

from .. import recon, sigcheck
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


def home_owner(adb) -> str:
    """`mFocusedApp` 指向的组件。这是 CleanYourTV 判定 Home 归属的权威依据。"""
    out = adb.shell("dumpsys activity activities", 40)
    for line in out.splitlines():
        if "mFocusedApp" in line:
            m = re.search(r"([A-Za-z0-9_.]+)/([A-Za-z0-9_.$]+)", line)
            if m:
                return "%s/%s" % (m.group(1), m.group(2))
    return ""


def installed_packages(adb) -> set:
    out = adb.shell("pm list packages", 60)
    return {line.split(":", 1)[1].strip()
            for line in out.splitlines() if line.startswith("package:")}


def preflight(adb) -> Dict[str, object]:
    """换桌面之前的现场勘察。只读。"""
    pkgs = installed_packages(adb)
    cvte = sorted(p for p in pkgs if p.startswith("com.cvte."))
    wifi_line = adb.shell("dumpsys wifi | grep cname=", 40)

    # 哪些厂商固件对第三方桌面的 HOME 声明有额外限制（需 relay / shim）
    vendor: List[str] = []
    if any(p.startswith(("com.coocaa.", "com.skyworth.")) for p in pkgs):
        vendor.append("创维/酷开")
    if any(p.startswith(("com.tcl.", "com.tcltv.")) for p in pkgs):
        vendor.append("TCL")
    if any(p.startswith(("com.mitv.", "com.xiaomi.", "com.miui.")) for p in pkgs):
        vendor.append("小米")

    return {
        "home": current_home(adb),
        "home_owner": home_owner(adb),
        "is_cvte": bool(cvte),
        "cvte_packages": cvte[:6],
        "setupwraith_owns_wifi": "setupwraith" in wifi_line,
        "vendor_home_risky": vendor,
        "package_count": len(pkgs),
    }


def uptime(adb) -> float:
    out = adb.shell("cat /proc/uptime", 15).strip()
    try:
        return float(out.split()[0])
    except (ValueError, IndexError):
        return -1.0


def reboot_and_verify(adb, pkg: str, timeout: int = 240, logger=print) -> List[Check]:
    """重启并确认「Home 回来了 + ADB 还在」。

    借鉴 CleanYourTV：CVTE 板卡换桌面后必须重启一次再确认，
    否则可能停在开机动画且 ADB 消失（其 #741）。
    """
    before = uptime(adb)
    adb.shell("reboot", 10)
    logger("  ⏳ 已发送重启，等待系统起来（最长 %ds）…" % timeout)

    deadline = time.time() + timeout
    booted = False
    while time.time() < deadline:
        time.sleep(8)
        try:
            adb.ensure_connected()
            if adb.shell("getprop sys.boot_completed", 15).strip() == "1":
                again = uptime(adb)
                if again >= 0 and (before < 0 or again < before - 5):
                    booted = True
                    break
        except Exception:
            continue

    checks: List[Check] = [
        Check(name="重启完成", passed=booted,
              detail="boot_completed=1 且开机时长已重置" if booted else "超时未见开机完成",
              fix="若停在开机动画，用原桌面 APK 重装并恢复默认 Home"),
    ]
    if not booted:
        return checks

    adb.shell("sleep 6", 15)
    owner = home_owner(adb)
    checks.append(Check(
        name="重启后 Home 仍在",
        passed=owner.startswith(pkg),
        detail="mFocusedApp=%s" % (owner or "未取到"),
        fix="在电视上按主页键选择桌面，或重跑 tvops reskin install",
    ))
    checks.append(Check(
        name="重启后 ADB 仍可用",
        passed=True,
        detail="能连上并读到 boot_completed，说明 ADB 通道未丢",
        hard=False,
    ))
    return checks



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
        logger=print, reboot_verify: bool = False,
        state_dir: str = ".tvops") -> Dict:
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

    # 1.5 现场勘察（CleanYourTV 的 Home guard 前置条件）
    pf = preflight(adb)
    result["preflight"] = pf
    if pf["is_cvte"]:
        logger("  ⚠️ 检测到 CVTE 板卡（%s）" % ", ".join(pf["cvte_packages"]))
        logger("     规则：保留 com.cvte.tv.launcher.* 不动；换桌面后必须重启复验 Home + ADB。")
    if pf["setupwraith_owns_wifi"]:
        logger("  ⚠️ setupwraith 持有已保存的 Wi-Fi：禁用它会同时失去 Wi-Fi 和 ADB。")
    if pf["vendor_home_risky"]:
        logger("  ⚠️ 检测到 %s：第三方桌面可能无法接管实体 HOME 键。"
               % " / ".join(pf["vendor_home_risky"]))
        logger("     这类机型通常要用桌面自带的 HOME 中转（relay）或厂商 shim；"
               "否则按 HOME 会回到原桌面。见 docs/knowledge/launcher-home-shims.md")
    if pf["home_owner"]:
        logger("  当前前台: %s" % pf["home_owner"])

    if pf["is_cvte"] and not reboot_verify:
        result["error"] = ("CVTE 板卡必须重启复验，请加 --reboot-verify 重跑。"
                           "（不加就可能在开机动画卡住且 ADB 消失）")
        logger("❌ " + result["error"])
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

    # 3.5 签名核对（防止上游被入侵后重新签名、或换密钥导致以后无法升级）
    sig = sigcheck.verify_or_record(adb, pkg, state_dir)
    result["signature"] = sig
    sig_ok = sig["status"] not in ("changed", "unknown")
    logger("  %s 签名：%s" % ("✅" if sig_ok else "⚠️", sig["message"]))
    if sig["status"] == "changed":
        logger("     ⛔ 签名与本地记录不一致，停止设 Home。请核对 APK 来源后再决定。")
        result["error"] = "签名指纹不一致，已停止"
        result["checks"] = [Check(name="签名一致", passed=False,
                                  detail=sig["message"]).to_dict()]
        return result

    # 4. 设 Home
    ok_home, msg_home = adp.set_home(adb, pkg, sdk)
    logger("  %s %s" % ("✅" if ok_home else "⚠️", msg_home))

    # 5. 验收
    checks: List[Check] = adp.verify(adb, pkg, original)
    result["checks"] = [c.to_dict() for c in checks]
    for c in checks:
        logger("  %s %s — %s" % ("✅" if c.passed else ("❌" if c.hard else "⚠️"), c.name, c.detail))

    # 5.5 Home 归属复核：以 mFocusedApp 为准，而不是"我以为设成功了"
    owner = home_owner(adb)
    result["home_owner"] = owner
    checks.append(Check(
        name="Home 已接管",
        passed=bool(owner) and owner.startswith(pkg),
        detail="mFocusedApp=%s" % (owner or "未取到"),
        hard=False,
        fix="在电视上按主页键选择「%s」并「始终」" % spec.name,
    ))
    logger("  %s Home 已接管 — mFocusedApp=%s"
           % ("✅" if checks[-1].passed else "⚠️ ", owner or "未取到"))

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

    # 6. 重启复验（CVTE 必做；其它板卡建议）
    if result["ok"] and reboot_verify:
        logger("")
        logger("▶ 重启复验")
        rb = reboot_and_verify(adb, pkg, logger=logger)
        result["checks"].extend(c.to_dict() for c in rb)
        for c in rb:
            logger("  %s %s — %s"
                   % ("✅" if c.passed else ("❌" if c.hard else "⚠️ "), c.name, c.detail))
        if any(c.hard and not c.passed for c in rb):
            result["ok"] = False
            result["error"] = "重启复验未通过，需人工介入"

    return result

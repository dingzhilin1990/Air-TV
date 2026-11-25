"""通用 APK 安装：给"不是桌面"的第三方 App 用。

`reskin` 只管桌面（装完要设 Home）。很多人实际只需要"把某个 APK 装到电视上"，
例如儿童防沉迷、播放器、投屏接收端。这个模块补的就是这一步。

三个细节来自实战/调研：
  · 包名靠安装前后 diff 反查，不要求用户先知道包名
  · 安装失败按错误码给可执行建议，而不是甩一段英文
  · 装完记录签名指纹，并提醒收尾（`tvops handover --close-adb`）
"""
from __future__ import annotations

import os
from typing import Dict, List

from . import recon, sigcheck

# 常见失败码 → 可执行建议
_FAILURE_HINTS = {
    "INSTALL_FAILED_VERIFICATION_FAILURE": (
        "固件拒绝了安装（签名校验）。尝试：\n"
        "  settings put global verifier_verify_adb_installs 0\n"
        "  然后重试；仍失败说明该固件要求商店签名，无法侧载。"
    ),
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": (
        "签名与已安装版本不一致。不要直接卸载（会丢设置和授权）：\n"
        "  先确认是不是同一个开发者签的；换官方渠道的包重试。"
    ),
    "INSTALL_FAILED_OLDER_SDK": (
        "这个包要求的 Android 版本比电视高。\n"
        "  找该项目的 legacy / lite 老版本包（很多电视项目会为 Android 4.x-5.x 单独出包）。"
    ),
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "电视存储不足，先清理或卸载不用的应用。",
    "INSTALL_PARSE_FAILED": "APK 损坏或下载不完整，重新下载后再试。",
    "INSTALL_FAILED_INVALID_APK": "APK 无效（可能被改过或下载不全）。",
    "INSTALL_FAILED_NO_MATCHING_ABIS": "ABI 不匹配（包只为 arm64/x86 编译），换通用包。",
}


def explain_failure(output: str) -> str:
    """把 adb install 的输出翻译成可执行建议。纯函数，便于测试。"""
    text = output or ""
    for code, hint in _FAILURE_HINTS.items():
        if code in text:
            return hint
    return (text.strip()[:300] or "安装失败（无输出）")


def install_apk(adb, apk: str, grant: bool = True, logger=print,
                state_dir: str = ".tvops", pin_signature: bool = True) -> Dict:
    """安装一个 APK，返回结果字典。"""
    result: Dict[str, object] = {
        "ok": False, "apk": apk, "package": "", "signature": {},
        "message": "", "hint": "",
    }

    if not os.path.isfile(apk):
        result["message"] = "APK 不存在：%s" % apk
        logger("❌ " + str(result["message"]))
        return result
    if not apk.lower().endswith(".apk"):
        result["message"] = "不是 .apk 文件：%s" % apk
        logger("❌ " + str(result["message"]))
        return result

    size_mb = os.path.getsize(apk) / 1024 / 1024
    logger("安装 %s（%.1f MB）…" % (os.path.basename(apk), size_mb))

    before = set(recon.list_packages(adb).keys())
    ok, out = adb.install(apk, grant=grant)
    after = set(recon.list_packages(adb).keys())
    new: List[str] = sorted(after - before)
    result["new_packages"] = new

    if not ok:
        result["message"] = out[:300]
        result["hint"] = explain_failure(out)
        logger("❌ 安装失败")
        logger("   " + str(result["hint"]).replace("\n", "\n   "))
        return result

    pkg = new[0] if len(new) == 1 else ""
    result["ok"] = True
    result["package"] = pkg
    logger("✅ 安装成功%s" % ("：" + pkg if pkg else "（覆盖安装，包名未变）"))

    if pkg and pin_signature:
        sig = sigcheck.verify_or_record(adb, pkg, state_dir)
        result["signature"] = sig
        mark = "✅" if sig["status"] in ("ok", "new") else "⚠️ "
        logger("   %s 签名：%s" % (mark, sig["message"]))

    return result


def post_install_hint(pkg: str) -> str:
    """装完之后该做什么。收尾这件事必须提醒，否则 ADB 一直开着。"""
    lines = [
        "装完了，两件事：",
        "  1. 需要给它悬浮窗/后台权限的，到设置里手动开（部分品牌重启后会撤销）。",
        "  2. 收工前跑 `tvops handover` 检查遗留，再决定是否 `--close-adb`。",
    ]
    if pkg:
        lines.append("  包名：%s" % pkg)
    return "\n".join(lines)

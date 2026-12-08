"""给 Guard 版桌面授权无障碍与通知监听。

Aerial / Tigris / HaloTV 的 Guard 变体**不声明 HOME**，靠无障碍把焦点抢回来。
它们 README 都要求用户去电视设置里手动打开两个开关——而国产电视经常把入口藏掉，
Aerial 的原话是"电视设置里没有这些入口时，Aerial 只能当普通 App 用"。

adb shell 有 WRITE_SECURE_SETTINGS，可以直接写 secure settings，省掉这一步。
Android 6 也能用（`settings` 是独立二进制，不依赖 `cmd`）。
"""
from __future__ import annotations

import re
from typing import Dict

SIGS = {
    "accessibility": "android.accessibilityservice.AccessibilityService",
    "notification": "android.service.notification.NotificationListenerService",
}
KEYS = {
    "accessibility": "enabled_accessibility_services",
    "notification": "enabled_notification_listeners",
}
_COMPONENT_RE: Dict[str, "re.Pattern[str]"] = {}   # pkg -> 预编译正则


def find_components(adb, pkg: str) -> Dict[str, str]:
    """从 `dumpsys package` 里找出这个包声明的无障碍/通知监听服务组件。"""
    text = adb.shell("dumpsys package %s" % pkg, 40) or ""
    comp_re = _COMPONENT_RE.get(pkg)
    if comp_re is None:
        comp_re = re.compile(r"(%s/[\w.$]+)" % re.escape(pkg))
        _COMPONENT_RE[pkg] = comp_re
    found: Dict[str, str] = {}
    current = ""
    for line in text.splitlines():
        m = comp_re.search(line)
        if m:
            current = m.group(1)
        for kind, sig in SIGS.items():
            if kind not in found and sig in line and current:
                found[kind] = current
    return found


def _add_to_setting(adb, key: str, comp: str) -> str:
    """把组件追加到 secure setting 的列表里，不覆盖已有项、不重复添加。"""
    cur = (adb.shell("settings get secure %s" % key, 15) or "").strip()
    items = [x for x in re.split(r"[:;]", cur) if x and x.lower() != "null"]
    if comp in items:
        return "already"
    items.append(comp)
    adb.shell("settings put secure %s %s" % (key, ";".join(items)), 20)
    if key == KEYS["accessibility"]:
        adb.shell("settings put secure accessibility_enabled 1", 15)
    return "ok"


def enable(adb, pkg: str, logger=print) -> Dict[str, str]:
    """授权该包声明的 guard 服务。返回 {kind: ok|already|missing}。"""
    comps = find_components(adb, pkg)
    out: Dict[str, str] = {}
    for kind, comp in comps.items():
        status = _add_to_setting(adb, KEYS[kind], comp)
        out[kind] = status
        logger("  %s %s：%s" % ("✅" if status in ("ok", "already") else "⚠️ ", kind, comp))
    for kind in SIGS:
        if kind not in comps:
            out[kind] = "missing"
            logger("  ⚠️  未发现 %s 服务声明（该变体可能不需要）" % kind)
    return out

"""ADB 开启指南与救援通道。

依据（两个 MIT 项目）：
  - BuddhaYi/android-tv-developer-enabler：9 种直达开发者选项的路径
  - code-ant/z7x-adb：通过系统属性开启 TCP ADB（极米系列）

本模块只做两件事：
  1. 输出分品牌/分情况的开启步骤（不依赖设备）
  2. 检查并恢复"救援通道"——确保 ADB 常开，避免清理完连不上
"""
from __future__ import annotations

from typing import Dict, List, Optional

# 常规入口（按品牌）
BY_BRAND: Dict[str, List[str]] = {
    "xiaomi": [
        "设置 → 关于 → 连按「产品型号」7 次",
        "设置 → 账号与安全 → 打开「ADB 调试」与「安装未知来源的应用」",
        "记下 IP：设置 → 网络 → 当前 Wi-Fi",
    ],
    "letv": [
        "设置 → 关于 → 连按版本号进入开发者模式",
        "开发者选项 → 打开「USB 调试」",
        "乐视多数机型 ADB 常开：persist.adb.tcp.port=5555",
    ],
    "tcl": [
        "设置 → 关于 → 本机信息 → 遥控器「上 下 左 右」（间隔 <1 秒）",
        "底部出现「更多」→ 打开 ADB",
    ],
    "sony": [
        "设置 → 系统 → 关于 → 连按「Android TV 操作系统版本」7 次",
        "设置 → 系统 → 开发者选项 → 打开「USB 调试」",
    ],
    "hisense": [
        "设置 → 设备偏好设置 → 关于 → 连按「版本号」7 次",
        "开发者选项 → 打开「USB 调试」或「网络调试」",
    ],
    "generic": [
        "设置 → 关于 → 连按「版本号 / Build」7 次",
        "开发者选项 → 打开「USB 调试」/「网络调试」/「ADB 调试」",
    ],
}

# 入口被隐藏时的 9 种替代路径（吸收自 android-tv-developer-enabler）
ALTERNATIVES: List[Dict[str, str]] = [
    {"n": "1", "way": "Intent: ACTION_APPLICATION_DEVELOPMENT_SETTINGS",
     "note": "标准入口，多数 ROM 可用（API 31+ 标记废弃但仍生效）"},
    {"n": "2", "way": "组件: com.android.settings.DevelopmentSettings",
     "note": "Android 8 之前的旧类名"},
    {"n": "3", "way": "组件: com.android.settings.development.DevelopmentSettingsActivity",
     "note": "Android 8+ 的新类名"},
    {"n": "4", "way": "SubSettings + DevelopmentSettingsDashboardFragment",
     "note": "通用 AOSP Fragment 路径"},
    {"n": "5", "way": "Intent: ACTION_DEVICE_INFO_SETTINGS → 手动点版本号 7 次",
     "note": "最通用，几乎必成"},
    {"n": "6", "way": "Settings.Global.putInt(adb_enabled, 1)",
     "note": "需 WRITE_SECURE_SETTINGS，普通电视通常被拒"},
    {"n": "7", "way": "shell: settings put global adb_enabled 1",
     "note": "需 root 或已连上 ADB（可作救援手段）"},
    {"n": "8", "way": "Intent: ACTION_SETTINGS",
     "note": "打开设置根页面，自己找"},
    {"n": "9", "way": "Intent: ACTION_WIRELESS_SETTINGS",
     "note": "个别 ROM 把 ADB 开关放在无线设置下"},
]

# 特殊机型
SPECIAL: List[Dict[str, str]] = [
    {"device": "极米 Z7X / H3S / Z9X / M1 / Z6 / Z8X",
     "way": "装 code-ant/z7x-adb 的 APK（约 200KB），打开即设置网络 ADB",
     "note": "前提：固件 ro.adb.secure=0、SELinux Permissive。卸载 APK 不会撤销已写入的 ADB 配置"},
    {"device": "华为 HarmonyOS 智慧屏",
     "way": "无公开可行方案",
     "note": "切换桌面后会失联，需恢复出厂，建议放弃"},
    {"device": "部分 TCL 中国区固件",
     "way": "先关安装校验：settings put global verifier_verify_adb_installs 0",
     "note": "仅影响安装，不影响 ADB 连接"},
    {"device": "纯 Tizen / webOS / Roku",
     "way": "不支持",
     "note": "不是 Android，没有 ADB"},
]


def render(brand: str = "", model: str = "") -> str:
    lines = ["# ADB 开启指南", ""]
    if brand:
        key = brand.lower()
        steps = None
        for k in BY_BRAND:
            if k in key:
                steps = BY_BRAND[k]
                break
        steps = steps or BY_BRAND["generic"]
        lines += ["## 常规入口（%s）" % (model or brand), ""]
        for i, s in enumerate(steps, 1):
            lines.append("%d. %s" % (i, s))
        lines.append("")

    lines += [
        "## 找不到开发者选项？按顺序试这 9 条",
        "",
        "| # | 方式 | 说明 |",
        "|---|---|---|",
    ]
    for a in ALTERNATIVES:
        lines.append("| %s | %s | %s |" % (a["n"], a["way"], a["note"]))
    lines += ["", "> 前 4 条是直达尝试，第 5 条最通用。第 6/7 条需要特权，普通电视通常无效。", ""]

    lines += ["## 特殊机型", "", "| 设备 | 方案 | 注意 |", "|---|---|---|"]
    for s in SPECIAL:
        lines.append("| %s | %s | %s |" % (s["device"], s["way"], s["note"]))
    lines += [
        "",
        "## 判断是不是真的打不开",
        "",
        "```bash",
        "# 电脑上试连，看具体报错",
        "adb connect <电视IP>:5555",
        "# connection refused  → 端口没开，ADB 未启用",
        "# timeout             → 网络不通或不在同一网段",
        "# unauthorized        → 已连上但未授权，电视上点「始终允许」",
        "```",
    ]
    return "\n".join(lines)


# ---------------- 救援通道 ----------------

def check_rescue(adb) -> Dict[str, str]:
    """检查"清理后还能不能连上"的关键配置。"""
    adb_enabled = adb.shell("settings get global adb_enabled", 20).strip()
    tcp_port = adb.prop("persist.adb.tcp.port")
    secure = adb.prop("ro.adb.secure")
    return {
        "adb_enabled": adb_enabled,
        "persist.adb.tcp.port": tcp_port,
        "ro.adb.secure": secure,
    }


def ensure_rescue(adb, port: int = 5555) -> Dict[str, str]:
    """尽量恢复 ADB 常开配置，保证出问题后还能远程救援。

    这不是"破解"——只在 ADB 已经连通的前提下，把标准设置写回去。
    写入失败就如实报告，不做无限重试。
    """
    before = check_rescue(adb)
    actions: List[str] = []

    if before["adb_enabled"] != "1":
        adb.shell("settings put global adb_enabled 1", 20)
        actions.append("settings put global adb_enabled 1")

    if not before["persist.adb.tcp.port"]:
        adb.shell("setprop persist.adb.tcp.port %d" % port, 20)
        actions.append("setprop persist.adb.tcp.port %d" % port)

    after = check_rescue(adb)
    return {
        "before": before,
        "after": after,
        "actions": actions,
        "ok": after["adb_enabled"] == "1" or before["adb_enabled"] == "1",
    }

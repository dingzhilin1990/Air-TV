"""三色分级与禁卸规则。

优先级（从高到低）：
    forbidden(硬编码) > forbidden(profile.keep) > red(profile.danger)
    > green(profile.disable) > yellow(profile.optional)
    > 系统包规则 > 关键词启发 > 默认 yellow

原则：**宁可漏判成 yellow，不可误判成 green。**
"""
from __future__ import annotations

from typing import Dict, List, Optional

GREEN = "green"
YELLOW = "yellow"
RED = "red"
FORBIDDEN = "forbidden"

RISK_ORDER = {GREEN: 0, YELLOW: 1, RED: 2, FORBIDDEN: 3}

# ⛔ 硬编码禁卸：删了电视会坏，任何参数都不执行（见 docs/SAFETY.md 第 3 节）
FORBIDDEN_EXACT: Dict[str, str] = {
    # 通用 Android
    "com.android.systemui": "系统 UI，卸载后黑屏",
    "com.android.settings": "系统设置",
    "com.android.packageinstaller": "应用安装器",
    "com.android.providers.settings": "系统设置存储",
    "com.android.providers.media": "媒体库",
    "com.android.providers.contacts": "联系人库",
    "com.android.shell": "shell 本体",
    "com.google.android.gms": "GMS 核心，缺了全线崩",
    "com.google.android.gsf": "GMS 框架",
    "com.google.android.permissioncontroller": "权限控制器，缺失后应用无法授权甚至起不来",
    "com.android.permissioncontroller": "权限控制器（AOSP 版），同上",
    "com.android.ext.services": "Android 扩展服务，缺失可能起不来",
    "com.android.ext.shared": "Android 扩展共享库，缺失可能起不来",
    "android.ext.services": "Android 扩展服务（裸名），缺失可能起不来",
    "android.ext.shared": "Android 扩展共享库（裸名），缺失可能起不来",
    "com.android.phone": "电话/通信栈，部分电视系统启动依赖",
    "android": "Android 框架本体",
    # 工厂/测试包：启动即翻转工厂模式标志，shell 无法撤销（CleanYourTV #884 同类事故）
    "com.cvte.tv.hkcfac": "CVTE 工厂测试包，启动会翻转工厂模式标志，shell 无法撤销",
    "mediatek.factorymenu.ui": "MTK 工厂菜单，同上",
    # 乐视 EUI（实测会卡开机）
    "com.stv.commonservice": "卸载后卡开机动画（boot_completed 空超 6 分钟）",
    "com.stv.appdaemon": "应用守护，卸载有卡开机风险",
    "com.stv.systemupgrade": "OTA 服务，卸载可能阻塞启动",
    "com.stv.deskplatform": "桌面本体，卸载后无 Home",
    "com.stv.systemui": "乐视系统 UI",
    # 小米 PatchWall
    "com.mitv.tvhome": "PatchWall 桌面本体",
    "com.mitv.codec.update": "解码器更新",
    "com.mitv.cloudcontrol": "云控",
    "com.miui.systemAdSolution": "小米广告投放（仅建议 disable，不建议 uninstall）",
    # 输入 / 遥控 / 音频（分类参考 Free My TV 的 PROTECTED 清单）
    "com.android.inputmethod.latin": "输入法：删除后无法用遥控器输入文字",
    "com.android.bluetooth": "蓝牙服务：遥控器配对与蓝牙音频依赖",
    "com.google.android.tv.remote.service": "电视遥控服务",
    "com.google.android.apps.tvremote": "Google TV 遥控",
    "com.android.tv.settings": "电视设置",
}

FORBIDDEN_PREFIX_REASON: Dict[str, str] = {
    "com.android.providers.": "系统 Provider",
    "com.android.server.": "系统服务实现",
    "com.google.android.overlay.modules.": "RRO 覆盖模块，缺失可能导致系统 UI 起不来",
    "android.": "Android 框架本体",
    "android.ext.": "Android 扩展服务",
    "com.cvte.tv.launcher.": "CVTE 板卡原厂桌面，禁用后可能无 Home（沿用 CleanYourTV 规则）",
}
FORBIDDEN_PREFIX = tuple(FORBIDDEN_PREFIX_REASON)

# 系统包前缀：默认 red，不轻易动
SYSTEM_PREFIX = (
    "com.android.",
    "com.google.android.",
    "android.",
    "com.mstar.",
)

# 绿色关键词：广告 / 推荐 / 推送 / 上报 / 商城 / 游戏 / 娱乐
GREEN_HINTS = (
    "advert", "admanager", "bootad", "adlib", "adsdk",
    "recommend", "guider", "promotion", "shop", "mall",
    "push", "message", "report", "telemetry", "analytics", "statistic",
    "appstore", "market", "game", "lottery", "signin",
    "news", "weather", "music", "video", "kids", "child", "live",
    "calendar", "wallpaper", "theme", "screensaver",
)

# 黄色关键词：功能类，删了少个功能
YELLOW_HINTS = (
    "miracast", "screenfly", "cast", "bluetooth", "remote",
    "filemanager", "input", "keyboard", "voice", "assistant",
)

# 明确不能碰的词（即使命中 green 关键词也要降级）
NEGATIVE_HINTS = (
    "systemui", "settings", "launcher", "home", "core", "framework",
    "firmware",      # 固件升级：默认保留（CleanYourTV 的规则）
)


class Classifier:
    def __init__(self, profile: Optional[dict] = None):
        p = profile or {}
        self.keep: Dict[str, str] = {k: "profile.keep" for k in p.get("keep", [])}
        self.danger: List[str] = list(p.get("danger", []))
        self.explicit_green: List[str] = list(p.get("disable", []))
        self.explicit_yellow: List[str] = list(p.get("optional", []))

    def classify(self, name: str, purpose: str = "") -> tuple:
        """返回 (risk, reason, source)。"""
        if name in FORBIDDEN_EXACT:
            return FORBIDDEN, FORBIDDEN_EXACT[name], "forbidden"
        if name in self.keep:
            return FORBIDDEN, "profile 标记为必须保留", "profile.keep"
        for pref, why in FORBIDDEN_PREFIX_REASON.items():
            if name.startswith(pref):
                return FORBIDDEN, f"{why}（{pref}）", "forbidden"

        if name in self.danger:
            return RED, "profile 标记为有风险，需逐项确认", "profile.danger"
        if name in self.explicit_green:
            return GREEN, purpose or "profile 明确列出的广告/预装", "profile"
        if name in self.explicit_yellow:
            return YELLOW, purpose or "profile 标记为可选功能", "profile"

        low = name.lower()
        if any(n in low for n in NEGATIVE_HINTS):
            return RED, "名称含系统关键组件关键词，需人工确认", "heuristic"

        for pref in SYSTEM_PREFIX:
            if name.startswith(pref):
                return RED, "系统应用，默认不动", "heuristic"

        if any(h in low for h in GREEN_HINTS):
            return GREEN, "命中广告/推荐/推送/娱乐类关键词", "heuristic"
        if any(h in low for h in YELLOW_HINTS):
            return YELLOW, "功能类预装，删除会少一个功能", "heuristic"
        return YELLOW, "未知用途，保守归为可选", "heuristic"

    @staticmethod
    def allowed(risk: str, include_yellow: bool = False, force: bool = False) -> bool:
        if risk == FORBIDDEN:
            return False
        if risk == GREEN:
            return True
        if risk == YELLOW:
            return include_yellow
        if risk == RED:
            return force
        return False

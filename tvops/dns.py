"""网关侧阻断方案导出。

设备侧无 root 时，静默回推治不了。这一层把"该拦什么、绝不能拦什么"
变成可直接粘贴到 AdGuard Home / hosts / 路由器的规则。
"""
from __future__ import annotations

from typing import Dict, List

# ✅ 建议拦截
BLOCK: Dict[str, str] = {
    # APK 静默下载 / OTA（upgrade-hdtv 是 2026-11-11 实测发现的真实升级通道）
    "g3.letv.com": "AdManager 等 APK 静默下载",
    "upgrade-hdtv.cp21.ott.cibntv.net": "APK 升级真实通道（实测命中）",
    "g3cn.cp21.ott.cibntv.net": "升级 CDN",
    "ota-scloud.cp21.ott.cibntv.net": "OTA 升级清单",
    # VAST 广告请求
    "ark.cp21.ott.cibntv.net": "VAST 广告请求",
    "ark.le.com": "VAST 广告（旧域）",
    "ark.letv.com": "VAST 广告（旧域）",
    "ark-letv.yysh.mgtv.com": "芒果系 VAST",
    "ark.vmoters.com": "第三方 VAST",
    "ark.letv-epg.wasu.tv": "华数系 VAST",
    # 上报
    "dc.cp21.ott.cibntv.net": "广告曝光上报",
    "dc.letv.com": "广告曝光上报",
    "dev.dc.letv.com": "广告调试上报",
    # 桌面推广位
    "stargazer-scloud.cp21.ott.cibntv.net": "桌面推广位 promotion",
    # 素材 CDN
    "g3com.cp21.ott.cibntv.net": "广告素材 CDN",
}

# ⛔ 绝不能拦（拦了桌面会异常/白屏/掉登录）
ALLOW: Dict[str, str] = {
    "api-oeco-itv.cp21.ott.cibntv.net": "动态配置 + 业务主接口",
    "accounts-scloud.cp21.ott.cibntv.net": "账号登录",
    "d-live-itv.cp21.ott.cibntv.net": "直播源",
    "membership-scloud.cp21.ott.cibntv.net": "会员鉴权",
    "vip.open.cp21.ott.cibntv.net": "VIP 支付",
    "tvp-api.cp21.ott.cibntv.net": "支付 API",
}

# DNS 拦不住的备用直连 IP（需防火墙层）
DIRECT_IPS: List[str] = ["42.81.251.166", "42.81.254.79", "101.236.15.233"]


def export(fmt: str = "adguard") -> str:
    fmt = (fmt or "adguard").lower()
    if fmt in ("adguard", "adguardhome", "agh"):
        lines = ["# TVOps 生成的 AdGuard Home 规则", "# 只拦广告与静默下载，不碰业务主接口", ""]
        for d, why in BLOCK.items():
            lines.append(f"! {why}")
            lines.append(f"||{d}^")
        lines.append("")
        lines.append("! ---- 以下域名禁止误拦 ----")
        for d, why in ALLOW.items():
            lines.append(f"! {d}  ({why})")
        lines.append("")
        lines.append("! 备用直连 IP（DNS 层无效，需防火墙）: " + ", ".join(DIRECT_IPS))
        return "\n".join(lines)

    if fmt in ("hosts", "host"):
        lines = ["# TVOps 生成的 hosts 规则（路由器 /etc/hosts 或设备 hosts）", ""]
        for d, why in BLOCK.items():
            lines.append(f"# {why}")
            lines.append(f"0.0.0.0 {d}")
            lines.append(f":: {d}")
        return "\n".join(lines)

    if fmt in ("router", "plain", "txt"):
        lines = ["# TVOps 域名黑名单（通用路由器/防火墙导入）", "# 一行一个，不含通配符"]
        lines.extend(sorted(BLOCK.keys()))
        lines.append("")
        lines.append("# 禁止拦截：")
        lines.extend(f"# ALLOW {d}" for d in ALLOW)
        lines.append("# DNS 拦不住的直连 IP：" + ", ".join(DIRECT_IPS))
        return "\n".join(lines)

    if fmt == "json":
        import json
        return json.dumps(
            {"block": [{"domain": d, "reason": r} for d, r in BLOCK.items()],
             "allow": [{"domain": d, "reason": r} for d, r in ALLOW.items()],
             "direct_ips": DIRECT_IPS},
            ensure_ascii=False, indent=2,
        )

    raise ValueError(f"未知格式: {fmt}（可选 adguard / hosts / router / json）")

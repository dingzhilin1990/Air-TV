from __future__ import annotations

import datetime
import os
import re
from typing import List, Optional

from .adb import Adb
from .model import Check, HealthReport

# 崩溃对话窗口的关键词
_CRASH_HINTS = ("Application Error", "ANR in", "已停止运行", "isn't responding", "崩溃")

def run(adb: Adb, launcher_pkg: str = "", screenshot: bool = True) -> HealthReport:
    checks: List[Check] = []

    # 1) 系统完成启动（硬）
    boot = adb.prop("sys.boot_completed")
    checks.append(Check(
        "系统启动完成", boot == "1",
        f"sys.boot_completed={boot or '空'}",
        hard=True,
        fix="若为空：可能卡在开机，检查是否卸载了守护服务；用系统分区 APK 装回",
    ))

    # 2) 没有卡在开机动画（硬）
    anim = adb.prop("init.svc.bootanim")
    checks.append(Check(
        "开机动画已停止", anim == "stopped",
        f"init.svc.bootanim={anim or '空'}",
        hard=True,
        fix="bootanim=running 超过 2 分钟说明启动被卡，参考 docs/SAFETY.md 第 6 节",
    ))

    # 3) 桌面进程存在（硬）
    launcher = launcher_pkg or ""
    if not launcher:
        focus = adb.shell("dumpsys window windows | grep mCurrentFocus", 20)
        m = re.search(r"u0\s+([a-zA-Z0-9_.]+)/", focus)
        launcher = m.group(1) if m else ""
    ps = adb.shell("ps", 25)
    has_launcher = bool(launcher) and launcher in ps
    checks.append(Check(
        "桌面进程存活", has_launcher,
        f"launcher={launcher or '未识别'}",
        hard=True,
        fix="桌面被停用或崩溃：pm install -r 装回原桌面，或重设默认 Home",
    ))

    # 4) 焦点不是崩溃对话框（软）
    focus_line = adb.shell("dumpsys window windows | grep mCurrentFocus", 20)
    crashed = any(h.lower() in focus_line.lower() for h in _CRASH_HINTS) or "mCurrentFocus=null" in focus_line
    checks.append(Check(
        "当前窗口正常", not crashed,
        focus_line.strip()[:120] or "无焦点",
        hard=False,
        fix="按遥控器返回/主页退出崩溃对话框，或重启",
    ))

    # 5) 崩溃计数（软）
    fatal = adb.shell("logcat -d -t 200 | grep -c 'FATAL EXCEPTION'", 35)
    try:
        n = int(fatal.strip().splitlines()[-1]) if fatal.strip() else 0
    except (ValueError, IndexError):
        n = 0
    checks.append(Check(
        "无崩溃循环", n <= 3,
        f"近 200 行 FATAL EXCEPTION 计数={n}",
        hard=False,
        fix="持续崩溃多为 /data/app 副本缺 oat/lib：pm uninstall <pkg> 删副本回系统原版",
    ))

    # 6) 截图非黑屏（软）
    if screenshot:
        png = adb.screencap()
        size = len(png) if png else 0
        checks.append(Check(
            "画面可显示", size > 20000,
            f"截图 {size} 字节",
            hard=False,
            fix="截图过小可能黑屏；检查信号源是否切到无输入的 HDMI",
        ))

    # 7) 网关可达（软）
    route = adb.shell("ip route 2>/dev/null | grep default", 20)
    gw = ""
    m = re.search(r"via\s+(\d+\.\d+\.\d+\.\d+)", route)
    if m:
        gw = m.group(1)
    if not gw:
        # 有些电视只有 on-link 路由（静态 IP 没填网关），这不是识别失败
        detail = "未配置默认路由（可能是静态 IP 且没填网关）"
    else:
        detail = f"gateway={gw}"
    ping = adb.shell(f"ping -c 1 -W 1 {gw}", 15) if gw else ""
    reachable = ("1 received" in ping) or ("1 packets received" in ping) or ("ttl=" in ping.lower())
    checks.append(Check(
        "网络连通", reachable,
        detail,
        hard=False,
        fix="检查电视 Wi-Fi/网线；若改过代理或 DNS，先恢复自动获取",
    ))

    hard_failed = any(c.hard and not c.passed for c in checks)
    if hard_failed:
        score = 0
    else:
        soft_fail = sum(1 for c in checks if not c.hard and not c.passed)
        score = max(0, 100 - soft_fail * 15)

    return HealthReport(
        ok=not hard_failed,
        score=score,
        checks=checks,
        checked_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )

# ---------------- 诊断报告（借鉴 MarcoTV HealthPanel / Diagnostics 的"可导出、可分享"设计） ----------------

def to_markdown(report: HealthReport, device: Optional[dict] = None) -> str:
    """把健康检查渲染成可直接贴到 Issue 里的 Markdown 报告。"""
    dev = device or {}
    lines = [
        "# Air-TV 诊断报告",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 时间 | {report.checked_at} |",
        f"| 结论 | {'✅ 正常' if report.ok else '❌ 异常'} |",
        f"| 健康分 | {report.score}/100 |",
    ]
    for k in ("brand", "model", "android", "sdk", "build", "launcher"):
        if dev.get(k):
            lines.append(f"| {k} | {dev[k]} |")
    lines += ["", "## 检查明细", "", "| 级别 | 检查项 | 结果 | 详情 |", "|---|---|---|:--:|"]
    for c in report.checks:
        lvl = "硬" if c.hard else "软"
        lines.append("| %s | %s | %s | %s |" % (
            lvl, c.name, "✅" if c.passed else ("❌" if c.hard else "⚠️"),
            (c.detail or "").replace("|", "\\|")[:120]))
    bad = [c for c in report.checks if not c.passed and c.fix]
    if bad:
        lines += ["", "## 修复建议", ""]
        for c in bad:
            lines.append(f"- **{c.name}**：{c.fix}")
    lines += ["", "> 本报告由 Air-TV 本地生成，不含任何上传行为。分享前请自行删去 MAC / 序列号等隐私字段。"]
    return "\n".join(lines)

def save_report(report: HealthReport, out_dir: str = ".airtv/reports",
                device: Optional[dict] = None) -> str:
    """写入 .airtv/reports/，保留历史，便于对比"变好了还是变坏了"。"""
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(out_dir, "health-%s.md" % stamp)
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_markdown(report, device))
    return path

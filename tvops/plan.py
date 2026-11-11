"""计划生成：profile + 扫描结果 → 可执行计划。

plan 是纯函数，同输入必得同输出，便于 review 与复现。
"""
from __future__ import annotations

import datetime
from typing import Dict, List, Optional

from .model import PackageEntry, Plan, Step
from .risk import FORBIDDEN, GREEN, RED, YELLOW, RISK_ORDER


def _sort_key(e: PackageEntry):
    return (RISK_ORDER.get(e.risk, 1), e.name)


def build(entries: List[PackageEntry], profile_name: str,
          device: Optional[dict] = None,
          batch: int = 5,
          include_yellow: bool = False,
          force: bool = False,
          dry_run: bool = True) -> Plan:
    picked: List[PackageEntry] = []
    for e in entries:
        if e.risk == FORBIDDEN:
            continue
        if e.risk == GREEN:
            picked.append(e)
        elif e.risk == YELLOW and include_yellow:
            picked.append(e)
        elif e.risk == RED and force:
            picked.append(e)

    picked.sort(key=_sort_key)
    size = max(1, batch)
    steps: List[Step] = []
    for i in range(0, len(picked), size):
        chunk = picked[i:i + size]
        steps.append(Step(
            action="uninstall_user0",
            packages=[c.name for c in chunk],
            batch=len(steps) + 1,
            gate=True,
        ))

    return Plan(
        profile=profile_name,
        device=device or {},
        steps=steps,
        created_at=datetime.datetime.now().isoformat(timespec="seconds"),
        dry_run=dry_run,
    )


def render(plan: Plan, entries: Optional[List[PackageEntry]] = None) -> str:
    """人类可读的计划预览。"""
    meta: Dict[str, PackageEntry] = {e.name: e for e in (entries or [])}
    lines = [
        f"计划 profile={plan.profile}  批次数={len(plan.steps)}  "
        f"包数={sum(len(s.packages) for s in plan.steps)}  dry_run={plan.dry_run}",
        "-" * 72,
    ]
    for s in plan.steps:
        lines.append(f"第 {s.batch} 批（{len(s.packages)} 个）")
        for pkg in s.packages:
            e = meta.get(pkg)
            if e:
                mark = {"green": "🟢", "yellow": "🟡", "red": "🔴"}.get(e.risk, "⚪")
                lines.append(f"  {mark} {pkg:<42} {e.purpose or e.reason}")
            else:
                lines.append(f"  ⚪ {pkg}")
    skipped = [e for e in (entries or []) if e.risk == FORBIDDEN]
    if skipped:
        lines.append("-" * 72)
        lines.append(f"⛔ 已跳过 {len(skipped)} 个禁卸包：")
        for e in skipped[:10]:
            lines.append(f"   {e.name:<42} {e.reason}")
        if len(skipped) > 10:
            lines.append(f"   …另有 {len(skipped) - 10} 个")
    return "\n".join(lines)


def summary_by_risk(entries: List[PackageEntry]) -> Dict[str, int]:
    out = {"green": 0, "yellow": 0, "red": 0, "forbidden": 0}
    for e in entries:
        out[e.risk] = out.get(e.risk, 0) + 1
    return out

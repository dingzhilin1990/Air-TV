"""执行层：分批应用 + 批间健康门禁 + 失败回滚该批。"""
from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from . import recon, verify
from .adb import Adb
from .model import Plan

# 连续多少批健康检查失败后熔断（借鉴 Free My TV 的 Watchdog：不无限重试）
MAX_CONSECUTIVE_FAIL = 2


@dataclass
class BatchResult:
    batch: int
    packages: List[str]
    ok: int = 0
    skipped: int = 0
    failed: List[str] = field(default_factory=list)
    health_ok: bool = True
    health_score: int = 100
    rolled_back: bool = False


@dataclass
class ApplyResult:
    started_at: str
    finished_at: str = ""
    batches: List[BatchResult] = field(default_factory=list)
    aborted: bool = False
    abort_reason: str = ""

    def to_dict(self) -> Dict:
        return {
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "aborted": self.aborted,
            "abort_reason": self.abort_reason,
            "batches": [
                {
                    "batch": b.batch, "packages": b.packages, "ok": b.ok,
                    "skipped": b.skipped, "failed": b.failed,
                    "health_ok": b.health_ok, "health_score": b.health_score,
                    "rolled_back": b.rolled_back,
                }
                for b in self.batches
            ],
        }

    def total_ok(self) -> int:
        return sum(b.ok for b in self.batches)


def _uninstall_user0(adb: Adb, pkg: str) -> str:
    out = adb.shell(f"pm uninstall --user 0 {pkg}", 45)
    return out.splitlines()[0].strip() if out.strip() else "(无输出)"


def _install_back(adb: Adb, pkg: str) -> str:
    """两步还原：装回 → 删掉 /data/app 副本（仅系统包）。"""
    apk = recon.system_apk(adb, pkg)
    if not apk:
        return "找不到系统分区 APK，跳过"
    r1 = adb.shell(f"pm install -r --user 0 {apk}", 60)
    ok1 = "Success" in r1
    # 仅当原包在 /system 下才需要删副本
    if ok1 and apk.startswith("/system"):
        adb.shell(f"pm uninstall {pkg}", 45)
    return "已还原" if ok1 else f"装回失败: {r1.splitlines()[0][:80]}"


def apply(adb: Adb, plan: Plan, yes: bool = False,
          health_check: bool = True,
          launcher: str = "",
          logger: Callable[[str], None] = print,
          out_dir: str = ".tvops") -> ApplyResult:
    result = ApplyResult(started_at=datetime.datetime.now().isoformat(timespec="seconds"))
    consecutive_fail = 0

    if plan.dry_run and not yes:
        logger("当前是 dry-run 计划，未执行。加 --yes 或重新 plan --execute 后执行。")
        result.aborted = True
        result.abort_reason = "dry-run"
        return result

    for step in plan.steps:
        batch = BatchResult(batch=step.batch, packages=list(step.packages))
        logger(f"\n▶ 第 {step.batch} 批（{len(step.packages)} 个包）")
        for pkg in step.packages:
            out = _uninstall_user0(adb, pkg)
            if "Success" in out:
                batch.ok += 1
                logger(f"  ✅ {pkg}")
            elif "not installed" in out.lower():
                batch.skipped += 1
                logger(f"  ⏭️  {pkg}（已是卸载状态）")
            else:
                batch.failed.append(pkg)
                logger(f"  ❌ {pkg} -> {out[:80]}")

        if health_check and step.gate:
            report = verify.run(adb, launcher)
            batch.health_ok = report.ok
            batch.health_score = report.score
            logger(f"  🩺 {report.summary()}")
            if not report.ok:
                logger("  ⚠️ 健康门禁未通过，回滚本批…")
                for pkg in step.packages:
                    logger(f"     ↩️ {pkg}: {_install_back(adb, pkg)}")
                batch.rolled_back = True

                # ★ 回滚后复验（借鉴 Free My TV 的 Watchdog 思路：不能假设回滚一定成功）
                after = verify.run(adb, launcher)
                logger(f"  🩺 回滚后复验：{after.summary()}")

                result.batches.append(batch)
                if not after.ok:
                    result.aborted = True
                    result.abort_reason = (
                        f"第 {step.batch} 批回滚后仍不健康（score={after.score}）。"
                        f"请立即执行：tvops restore --last"
                    )
                    break

                consecutive_fail += 1
                if consecutive_fail >= MAX_CONSECUTIVE_FAIL:
                    result.aborted = True
                    result.abort_reason = (
                        f"连续 {consecutive_fail} 批健康检查失败，已熔断。"
                        f"建议排查后执行：tvops restore --last"
                    )
                    break
                continue

            consecutive_fail = 0

        result.batches.append(batch)

    result.finished_at = datetime.datetime.now().isoformat(timespec="seconds")
    _persist(result, out_dir)
    return result


def _persist(result: ApplyResult, out_dir: str) -> None:
    try:
        os.makedirs(out_dir, exist_ok=True)
        stamp = result.started_at.replace(":", "").replace("-", "")
        path = os.path.join(out_dir, f"apply-{stamp}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)
    except OSError:
        pass

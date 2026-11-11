"""核心数据结构。

这些对象是各模块之间唯一的契约，改字段要同时改 DESIGN.md 第 4 节。
"""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class DeviceProfile:
    serial: str = ""
    model: str = ""
    brand: str = ""
    android: str = ""
    sdk: int = 0
    build: str = ""
    launcher: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DeviceProfile":
        allowed = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in allowed})

    def slug(self) -> str:
        raw = f"{self.brand}-{self.model}".lower()
        return "".join(c if c.isalnum() or c in "-_" else "-" for c in raw).strip("-")


@dataclass
class PackageEntry:
    name: str
    path: str = ""
    installed: bool = True
    updated: bool = False          # 是否为 /data/app 升级副本
    label: str = ""
    purpose: str = ""
    risk: str = "yellow"           # green | yellow | red | forbidden
    reason: str = ""
    source: str = ""               # forbidden | profile | heuristic

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class Step:
    action: str
    packages: List[str]
    batch: int = 1
    gate: bool = True              # 执行后是否跑健康门禁

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class Plan:
    profile: str
    device: Dict[str, Any] = field(default_factory=dict)
    steps: List[Step] = field(default_factory=list)
    created_at: str = ""
    dry_run: bool = True

    def all_packages(self) -> List[str]:
        out: List[str] = []
        for s in self.steps:
            out.extend(s.packages)
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile": self.profile,
            "device": self.device,
            "created_at": self.created_at,
            "dry_run": self.dry_run,
            "steps": [s.to_dict() for s in self.steps],
        }

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str) -> "Plan":
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        steps = [Step(**s) for s in d.get("steps", [])]
        return cls(
            profile=d.get("profile", ""),
            device=d.get("device", {}),
            steps=steps,
            created_at=d.get("created_at", ""),
            dry_run=d.get("dry_run", True),
        )


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""
    hard: bool = True
    fix: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class HealthReport:
    ok: bool
    score: int
    checks: List[Check] = field(default_factory=list)
    checked_at: str = ""

    def failures(self, hard_only: bool = False) -> List[Check]:
        return [c for c in self.checks if not c.passed and (c.hard or not hard_only)]

    def summary(self) -> str:
        status = "OK" if self.ok else "FAIL"
        bad = [c.name for c in self.failures(hard_only=True)]
        tail = (" 失败项: " + ", ".join(bad)) if bad else ""
        return f"[{status}] 健康分 {self.score}/100{tail}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "score": self.score,
            "checked_at": self.checked_at,
            "checks": [c.to_dict() for c in self.checks],
        }

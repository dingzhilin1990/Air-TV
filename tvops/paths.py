"""随包分发的数据文件定位。

为什么要这个模块：`profiles/` 以前在仓库根，`pip install` 之后就不存在了。
现在数据在 `tvops/data/profiles/`，随 wheel 一起分发，因此必须用**包内相对定位**，
不能再用 `dirname(dirname(__file__))` 拼仓库根。

兼容三种写法，老文档和命令行都不用改：

    letv-f55                        → tvops/data/profiles/letv-f55.json
    letv-f55.json                   → 同上
    profiles/letv-f55.json          → 同上（旧的直觉写法）
    /abs/path/x.json                → 原样返回（用户自己的 profile 优先）

另外允许用环境变量覆盖，便于用户在不改包的情况下放自己的数据：

    TVOPS_DATA=/path/to/data        → 覆盖 data 目录
    TVOPS_LAUNCHERS=/path/to.json   → 单独覆盖桌面注册表
"""
from __future__ import annotations

import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("TVOPS_DATA") or os.path.join(PACKAGE_DIR, "data")
PROFILES_DIR = os.path.join(DATA_DIR, "profiles")


def _norm(rel: str) -> str:
    rel = (rel or "").strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    if rel.startswith("profiles/"):
        rel = rel[len("profiles/"):]
    return rel


def data_file(rel: str) -> str:
    """data 目录下的文件。存在则返回绝对路径，否则返回按包内路径拼出的位置。"""
    if not rel:
        return DATA_DIR
    if os.path.isabs(rel):
        return rel
    candidate = os.path.join(DATA_DIR, _norm(rel))
    if os.path.exists(candidate):
        return candidate
    # 兼容旧写法：profiles/x.json 落在 data/profiles 下
    legacy = os.path.join(PROFILES_DIR, _norm(rel))
    return legacy if os.path.exists(legacy) else candidate


def profile_path(name_or_path: str) -> str:
    """解析机型 profile 路径。规则见模块文档。"""
    raw = (name_or_path or "").strip()
    if not raw:
        return generic_profile()
    # 用户显式给了存在的相对/绝对路径，优先用他的
    if os.path.isabs(raw) or os.path.exists(raw):
        return raw
    name = _norm(raw)
    if not name.endswith(".json"):
        name += ".json"
    return os.path.join(PROFILES_DIR, name)


def generic_profile() -> str:
    return os.path.join(PROFILES_DIR, "generic-androidtv.json")


def launchers_registry() -> str:
    override = os.environ.get("TVOPS_LAUNCHERS")
    if override and os.path.exists(override):
        return override
    return os.path.join(PROFILES_DIR, "launchers.json")


def focus_bank(name: str = "") -> str:
    """题库路径。空则返回示例题库。"""
    if not name:
        return os.path.join(PROFILES_DIR, "focus-bank.sample.jsonl")
    if os.path.isabs(name) or os.path.exists(name):
        return name
    return data_file(name)

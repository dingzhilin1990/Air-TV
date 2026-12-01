from __future__ import annotations

import json
import os
import re
from typing import Dict, Optional, Tuple

# signatures=PackageSignatures{91bd6a5 [a1b2c3d4]}
_SIG_RE = re.compile(r"signatures=PackageSignatures\{[0-9a-fA-F]+\s*\[([0-9a-fA-F]+)\]")
# 兼容多签名 / 其它排版
_SIG_ANY = re.compile(r"signatures=PackageSignatures\{[^}]*?\[([0-9a-fA-F]+)\]")

STORE_NAME = "signatures.json"

def parse_fingerprint(dumpsys_text: str) -> str:
    """从 `dumpsys package <pkg>` 文本里取签名指纹。取不到返回空串。"""
    if not dumpsys_text:
        return ""
    m = _SIG_RE.search(dumpsys_text) or _SIG_ANY.search(dumpsys_text)
    return m.group(1).lower() if m else ""

def fingerprint(adb, pkg: str) -> Tuple[str, str]:
    """返回 (指纹, 错误说明)。"""
    out = adb.shell(f"dumpsys package {pkg}", 40)
    if "Unable to find package" in out or not out.strip():
        return "", "包不存在或 dumpsys 无输出"
    fp = parse_fingerprint(out)
    return fp, ("" if fp else "dumpsys 输出里没有 signatures 字段")

def _store_path(state_dir: str) -> str:
    return os.path.join(state_dir, STORE_NAME)

def load_store(state_dir: str = ".airtv") -> Dict[str, str]:
    try:
        with open(_store_path(state_dir), encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError):
        return {}

def save_store(store: Dict[str, str], state_dir: str = ".airtv") -> bool:
    try:
        os.makedirs(state_dir, exist_ok=True)
        with open(_store_path(state_dir), "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2, sort_keys=True)
        return True
    except OSError:
        return False

def verdict(recorded: Optional[str], expected: str, current: str) -> Tuple[str, str]:
    if not current:
        return "unknown", "读不到签名指纹，无法确认来源（不视为通过）"
    pin = (expected or recorded or "").lower()
    if not pin:
        return "new", "首次记录签名指纹，请与上游公布的值核对"
    if pin == current.lower():
        return "ok", "签名指纹一致"
    return "changed", f"签名指纹变了（期望 {pin} / 实际 {current}）—— 可能被替换或上游换了密钥"

def verify_or_record(adb, pkg: str, state_dir: str = ".airtv",
                     expected: str = "") -> Dict[str, str]:
    """校验签名；首次见到的写入本地记录。"""
    current, err = fingerprint(adb, pkg)
    store = load_store(state_dir)
    recorded = store.get(pkg)
    status, message = verdict(recorded, expected, current)

    if status == "new" and current:
        store[pkg] = current
        save_store(store, state_dir)
        message += f"（已记录 {current}）"

    return {
        "package": pkg,
        "status": status,
        "fingerprint": current,
        "expected": (expected or recorded or ""),
        "message": message if not err else f"{message}；{err}",
    }

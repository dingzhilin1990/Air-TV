"""Focus（儿童模式）：按策略限制娱乐类 App，答题解锁。

设计取向
--------
思想来自 PoHW（答题才放行），但**代码与题库全部自写**，不复制其任何实现。
两者形态不同，这是有意的：

    PoHW  装一个电视端 App，用悬浮窗盖在视频上答题
    我们  不装任何 TV 端 App：到点直接禁用娱乐包（视频会被杀掉），
          答题在手机浏览器里做，通过后 `pm enable` 放行 N 分钟

为什么不装 TV 端 App：我们没有 Android 构建链，装了也无法验证；
而且 PoHW 的实测已经证明这条路有三个硬约束（悬浮窗权限重启后被撤销、
后台被杀、无法暂停第三方播放器），见 knowledge/pohw-notes.md。

代价要说清楚：做不到"视频中途弹题"，只能"到点踢出"。这是能力边界，不是 bug。

所有动作都是 `pm disable-user` / `pm enable`，与 apply 同一套语义：可逆、不产生副本。
"""
from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
import random
import re
import secrets
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import risk

PHASE_LOCKED = "locked"
PHASE_UNLOCKED = "unlocked"

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_INDEX = {d: i for i, d in enumerate(WEEKDAYS)}

_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

DEFAULT_STATE = {
    "day": "",
    "phase": PHASE_UNLOCKED,
    "used_seconds": 0,
    "unlocks_today": 0,
    "locked_at": "",
    "unlock_until": "",
    "last_reason": "",
}


# ---------------- 时间与时段 ----------------

def parse_hhmm(text: str) -> int:
    """'16:00' → 960（分钟）。非法抛 ValueError。"""
    m = _TIME_RE.match((text or "").strip())
    if not m:
        raise ValueError("时间格式应为 HH:MM，收到 %r" % text)
    return int(m.group(1)) * 60 + int(m.group(2))


def in_window(windows: List[Dict], now: datetime.datetime) -> bool:
    """now 是否落在任一允许时段内。支持跨零点（如 21:00-23:30 不跨；22:00-01:00 跨）。"""
    if not windows:
        return False
    day = WEEKDAYS[now.weekday()]
    minutes = now.hour * 60 + now.minute
    for w in windows:
        days = [d.lower() for d in (w.get("days") or WEEKDAYS)]
        if day not in days:
            continue
        try:
            start = parse_hhmm(w.get("start", "00:00"))
            end = parse_hhmm(w.get("end", "23:59"))
        except ValueError:
            continue
        if start <= end:
            if start <= minutes <= end:
                return True
        else:                      # 跨零点
            if minutes >= start or minutes <= end:
                return True
    return False


def next_window_start(windows: List[Dict], now: datetime.datetime) -> str:
    """下一次进入时段的时间（人类可读）。算不出来返回空串。"""
    best = None
    for delta in range(0, 8):
        day = now + datetime.timedelta(days=delta)
        name = WEEKDAYS[day.weekday()]
        for w in windows:
            days = [d.lower() for d in (w.get("days") or WEEKDAYS)]
            if name not in days:
                continue
            try:
                start = parse_hhmm(w.get("start", "00:00"))
            except ValueError:
                continue
            candidate = day.replace(hour=start // 60, minute=start % 60, second=0, microsecond=0)
            if candidate > now and (best is None or candidate < best):
                best = candidate
    return best.strftime("%m-%d %H:%M") if best else ""


# ---------------- 策略 ----------------

def default_policy() -> Dict:
    return {
        "version": 1,
        "child": {"name": "", "grade": 3},
        "windows": [
            {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "16:00", "end": "22:00"},
            {"days": ["sat", "sun"], "start": "09:00", "end": "21:00"},
        ],
        "daily_budget_minutes": 60,
        "unlock_minutes": 20,
        "max_unlocks_per_day": 3,
        "quiz": {
            "questions": 3,
            "pass_ratio": 0.6,
            "bank": "profiles/focus-bank.sample.jsonl",
            "retry_same_question": 1,
        },
        "targets": [],
        "always_allow": [
            "com.android.settings",
            "com.android.tv.settings",
            "com.android.systemui",
        ],
        "outside_window": "allow",
        "password_hash": "",
    }


def validate_policy(policy: Dict) -> List[str]:
    """返回问题列表；空列表表示可用。"""
    errors: List[str] = []
    if not isinstance(policy, dict):
        return ["策略必须是 JSON 对象"]

    grade = (policy.get("child") or {}).get("grade")
    if not isinstance(grade, int) or not (1 <= grade <= 6):
        errors.append("child.grade 必须是 1-6 的整数")

    try:
        budget = int(policy.get("daily_budget_minutes", 0))
        if budget <= 0:
            errors.append("daily_budget_minutes 必须大于 0")
    except (TypeError, ValueError):
        errors.append("daily_budget_minutes 必须是整数")

    try:
        if int(policy.get("unlock_minutes", 0)) <= 0:
            errors.append("unlock_minutes 必须大于 0")
    except (TypeError, ValueError):
        errors.append("unlock_minutes 必须是整数")

    try:
        if int(policy.get("max_unlocks_per_day", 3)) < 0:
            errors.append("max_unlocks_per_day 不能为负")
    except (TypeError, ValueError):
        errors.append("max_unlocks_per_day 必须是整数")

    windows = policy.get("windows") or []
    if not windows:
        errors.append("windows 不能为空（否则永远不会上锁）")
    for i, w in enumerate(windows):
        try:
            parse_hhmm(w.get("start"))
            parse_hhmm(w.get("end"))
        except ValueError as e:
            errors.append("windows[%d] %s" % (i, e))
        days = [d.lower() for d in (w.get("days") or [])]
        if not days:
            errors.append("windows[%d].days 不能为空" % i)
        for d in days:
            if d not in DAY_INDEX:
                errors.append("windows[%d] 有非法星期：%s" % (i, d))

    outside = policy.get("outside_window", "allow")
    if outside not in ("allow", "block"):
        errors.append("outside_window 只能是 allow 或 block")

    targets = policy.get("targets") or []
    allow = set(policy.get("always_allow") or [])
    if not targets:
        errors.append("targets 为空：没有可限制的应用（先跑 tvops focus init）")
    overlap = sorted(set(targets) & allow)
    if overlap:
        errors.append("这些包同时在 targets 和 always_allow 里：%s" % ", ".join(overlap))

    # 安全：绝不允许把系统关键包放进 targets
    for pkg in targets:
        if pkg in risk.FORBIDDEN_EXACT:
            errors.append("targets 含硬禁包 %s（%s）" % (pkg, risk.FORBIDDEN_EXACT[pkg]))
        for pref in risk.FORBIDDEN_PREFIX:
            if pkg.startswith(pref):
                errors.append("targets 含系统包 %s（匹配禁卸前缀 %s）" % (pkg, pref))

    q = policy.get("quiz") or {}
    try:
        if int(q.get("questions", 0)) <= 0:
            errors.append("quiz.questions 必须大于 0")
    except (TypeError, ValueError):
        errors.append("quiz.questions 必须是整数")
    try:
        ratio = float(q.get("pass_ratio", 0))
        if not (0 < ratio <= 1):
            errors.append("quiz.pass_ratio 必须在 (0, 1]")
    except (TypeError, ValueError):
        errors.append("quiz.pass_ratio 必须是小数")

    return errors


def load_policy(path: str) -> Dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_policy(policy: Dict, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(policy, f, ensure_ascii=False, indent=2)


# ---------------- 密码 ----------------

def hash_password(password: str, iterations: int = 200_000) -> str:
    """pbkdf2_sha256$迭代$盐$哈希（盐与哈希均为 hex）。"""
    if not password or len(password) < 4:
        raise ValueError("家长密码至少 4 位")
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt, dk.hex())


def verify_password(password: str, stored: str) -> bool:
    if not stored:
        return False
    try:
        algo, iters, salt, digest = (stored or "").split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode(),
                                 salt.encode(), int(iters))
        return hmac.compare_digest(dk.hex(), digest)
    except (ValueError, TypeError):
        return False


# ---------------- 状态 ----------------

def today_str(now: Optional[datetime.datetime] = None) -> str:
    return (now or datetime.datetime.now()).strftime("%Y-%m-%d")


def load_state(path: str) -> Dict:
    state = dict(DEFAULT_STATE)
    try:
        with open(path, encoding="utf-8") as f:
            state.update(json.load(f))
    except (OSError, ValueError):
        pass
    return state


def save_state(state: Dict, path: str) -> bool:
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def roll_day(state: Dict, now: datetime.datetime) -> Dict:
    """跨天重置当日用量。"""
    t = today_str(now)
    if state.get("day") != t:
        state["day"] = t
        state["used_seconds"] = 0
        state["unlocks_today"] = 0
        state["phase"] = PHASE_UNLOCKED
        state["unlock_until"] = ""
        state["locked_at"] = ""
    return state


def log_event(path: str, event: str, **fields) -> None:
    """追加一行审计日志。失败静默（不影响主流程）。"""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        rec = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "event": event}
        rec.update(fields)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---------------- 决策 ----------------

@dataclass
class Decision:
    allowed: bool
    reason: str
    counting: bool = False               # 本刻是否计入观看时长
    remaining_seconds: int = 0
    unlock_until: str = ""
    detail: str = ""


def decide(policy: Dict, state: Dict, now: Optional[datetime.datetime] = None) -> Decision:
    """纯函数：给定策略与状态，判断"现在该不该放行"。"""
    now = now or datetime.datetime.now()
    state = roll_day(dict(state), now)
    windows = policy.get("windows") or []

    try:
        budget = int(policy.get("daily_budget_minutes", 60)) * 60
    except (TypeError, ValueError):
        budget = 3600
    used = int(state.get("used_seconds", 0))
    remaining = max(0, budget - used)

    until_raw = state.get("unlock_until") or ""
    until = None
    if until_raw:
        try:
            until = datetime.datetime.fromisoformat(until_raw)
        except ValueError:
            until = None
    if until and until > now:
        # 答题换来的时间独立于每日配额，不占用预算
        return Decision(True, "答题放行中", counting=False,
                        remaining_seconds=int((until - now).total_seconds()),
                        unlock_until=until_raw,
                        detail="额外时间，到期 %s" % until.strftime("%H:%M"))

    if not in_window(windows, now):
        if policy.get("outside_window", "allow") == "block":
            return Decision(False, "不在允许时段", counting=False,
                            remaining_seconds=remaining,
                            detail="下次开始 %s" % next_window_start(windows, now))
        return Decision(True, "不在限制时段", counting=False,
                        remaining_seconds=remaining, detail="白天/非时段不限制")

    if remaining <= 0:
        try:
            max_unlocks = int(policy.get("max_unlocks_per_day", 3))
        except (TypeError, ValueError):
            max_unlocks = 3
        used_unlocks = int(state.get("unlocks_today", 0))
        left = max(0, max_unlocks - used_unlocks)
        if left <= 0:
            return Decision(False, "今日额度与解锁次数都已用完", counting=False,
                            remaining_seconds=0,
                            detail="明天再来；家长可用 tvops focus reset 临时解除")
        return Decision(False, "今日额度已用完", counting=False,
                        remaining_seconds=0,
                        detail="答对题目可再放行 %s 分钟（今日还剩 %d 次）"
                               % (policy.get("unlock_minutes", 20), left))

    return Decision(True, "额度内", counting=True, remaining_seconds=remaining,
                    detail="剩余 %d 分钟" % (remaining // 60))


# ---------------- 题库 ----------------

BANK_FIELDS = ("id", "grade", "subject", "q", "options", "answer")


def load_bank(path: str) -> List[Dict]:
    items: List[Dict] = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                obj = json.loads(line)
            except ValueError as e:
                raise ValueError("第 %d 行不是合法 JSON：%s" % (lineno, e))
            obj["_line"] = lineno
            items.append(obj)
    return items


def validate_bank(items: List[Dict]) -> List[str]:
    errors: List[str] = []
    seen = set()
    for it in items:
        line = it.get("_line", "?")
        for k in BANK_FIELDS:
            if k not in it:
                errors.append("第 %s 行缺字段 %s" % (line, k))
        if not errors or True:
            pass
        opts = it.get("options") or []
        if not isinstance(opts, list) or len(opts) < 2:
            errors.append("第 %s 行 options 至少 2 个" % line)
        idx = it.get("answer")
        if not isinstance(idx, int) or idx < 0 or (isinstance(opts, list) and idx >= len(opts)):
            errors.append("第 %s 行 answer 必须是 0..%d 的下标" % (line, max(0, len(opts) - 1)))
        g = it.get("grade")
        if not isinstance(g, int) or not (1 <= g <= 6):
            errors.append("第 %s 行 grade 必须是 1-6" % line)
        i = it.get("id")
        if i in seen:
            errors.append("第 %s 行 id 重复：%s" % (line, i))
        seen.add(i)
    return errors


def pick_questions(bank: List[Dict], grade: int, count: int,
                   rng: Optional[random.Random] = None) -> List[Dict]:
    """按年级上限抽题（只抽 <= 孩子年级的）。不够时用全部可用题。"""
    rng = rng or random.Random()
    pool = [q for q in bank if isinstance(q.get("grade"), int) and q["grade"] <= grade]
    if not pool:
        pool = list(bank)
    rng.shuffle(pool)
    return pool[:max(1, count)]


def grade_answers(questions: List[Dict], answers: List[int],
                  pass_ratio: float) -> Tuple[bool, int, List[Dict]]:
    """返回 (是否通过, 答对数, 明细)。answers 用 -1 表示未答。"""
    details: List[Dict] = []
    correct = 0
    for i, q in enumerate(questions):
        given = answers[i] if i < len(answers) else -1
        ok = given == q.get("answer")
        if ok:
            correct += 1
        details.append({
            "id": q.get("id"),
            "q": q.get("q"),
            "given": given,
            "answer": q.get("answer"),
            "ok": ok,
            "explain": q.get("explain", ""),
        })
    need = max(1, int(round(len(questions) * pass_ratio)))
    return correct >= need, correct, details


# ---------------- 设备动作 ----------------

def _installed(adb) -> set:
    out = adb.shell("pm list packages", 60)
    return {line.split(":", 1)[1].strip()
            for line in out.splitlines() if line.startswith("package:")}


def _disabled(adb) -> set:
    out = adb.shell("pm list packages -d", 60)
    return {line.split(":", 1)[1].strip()
            for line in out.splitlines() if line.startswith("package:")}


def _refuse(pkg: str, policy: Dict) -> str:
    """返回拒绝原因；空串表示可以操作。"""
    if pkg in set(policy.get("always_allow") or []):
        return "always_allow 白名单"
    if pkg in risk.FORBIDDEN_EXACT:
        return "硬禁包"
    for pref in risk.FORBIDDEN_PREFIX:
        if pkg.startswith(pref):
            return "系统包（%s）" % pref
    if "launcher" in pkg.lower() or "deskplatform" in pkg.lower():
        return "疑似桌面，不参与限制"
    return ""


def lock(adb, policy: Dict, logger=print, state_path: str = "") -> Dict:
    """禁用 targets 里已安装且未被禁用的包。"""
    installed = _installed(adb)
    disabled = _disabled(adb)
    result = {"locked": [], "skipped": [], "failed": [], "ok": False}

    for pkg in policy.get("targets") or []:
        reason = _refuse(pkg, policy)
        if reason:
            result["skipped"].append((pkg, reason))
            logger("  ⏭️  %s（%s）" % (pkg, reason))
            continue
        if pkg not in installed:
            result["skipped"].append((pkg, "未安装"))
            logger("  ⏭️  %s（未安装）" % pkg)
            continue
        if pkg in disabled:
            result["skipped"].append((pkg, "已禁用"))
            continue
        out = adb.shell("pm disable-user --user 0 %s" % pkg, 45)
        if "new state: disabled" in out.lower():
            result["locked"].append(pkg)
            logger("  🔒 %s" % pkg)
        else:
            result["failed"].append((pkg, out.splitlines()[0][:80] if out.strip() else "无输出"))
            logger("  ❌ %s -> %s" % (pkg, result["failed"][-1][1]))

    result["ok"] = not result["failed"]
    if state_path:
        log_event(os.path.join(os.path.dirname(state_path), "focus-log.jsonl"),
                  "lock", locked=result["locked"], failed=len(result["failed"]))
    return result


def unlock(adb, policy: Dict, minutes: int, state: Dict, state_path: str,
           logger=print) -> Dict:
    """启用 targets，并写入临时放行到期时间。"""
    now = datetime.datetime.now()
    state = roll_day(state, now)
    try:
        max_unlocks = int(policy.get("max_unlocks_per_day", 3))
    except (TypeError, ValueError):
        max_unlocks = 3
    if int(state.get("unlocks_today", 0)) >= max_unlocks:
        logger("  ⛔ 今日解锁次数已用完（%d 次），明天再来" % max_unlocks)
        return {"enabled": [], "failed": [], "unlock_until": "", "ok": False,
                "error": "今日解锁次数已用完"}

    result = {"enabled": [], "failed": [], "unlock_until": "", "ok": False}
    disabled = _disabled(adb)

    for pkg in policy.get("targets") or []:
        if _refuse(pkg, policy):
            continue
        if pkg not in disabled:
            continue
        out = adb.shell("pm enable %s" % pkg, 45)
        if "new state: enabled" in out.lower():
            result["enabled"].append(pkg)
            logger("  🔓 %s" % pkg)
        else:
            result["failed"].append((pkg, out.splitlines()[0][:80] if out.strip() else "无输出"))
            logger("  ❌ %s -> %s" % (pkg, result["failed"][-1][1]))

    until = now + datetime.timedelta(minutes=max(1, int(minutes)))
    state["phase"] = PHASE_UNLOCKED
    state["unlocks_today"] = int(state.get("unlocks_today", 0)) + 1
    state["unlock_until"] = until.isoformat(timespec="seconds")
    state["locked_at"] = ""
    state["last_reason"] = "quiz"
    save_state(state, state_path)

    result["unlock_until"] = state["unlock_until"]
    result["ok"] = not result["failed"]
    log_event(os.path.join(os.path.dirname(state_path), "focus-log.jsonl"),
              "unlock", minutes=minutes, enabled=result["enabled"])
    return result


def mark_locked(state: Dict, state_path: str, reason: str) -> None:
    state["phase"] = PHASE_LOCKED
    state["locked_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    state["unlock_until"] = ""
    state["last_reason"] = reason
    save_state(state, state_path)
    log_event(os.path.join(os.path.dirname(state_path), "focus-log.jsonl"),
              "lock_reason", reason=reason)


def restore_all(adb, policy: Dict, logger=print) -> Dict:
    """无条件恢复 targets（不需要密码，但要 --yes）。"""
    disabled = _disabled(adb)
    done, failed = [], []
    for pkg in policy.get("targets") or []:
        if pkg not in disabled:
            continue
        out = adb.shell("pm enable %s" % pkg, 45)
        if "new state: enabled" in out.lower():
            done.append(pkg)
            logger("  ✅ %s 已恢复" % pkg)
        else:
            failed.append((pkg, out.splitlines()[0][:80] if out.strip() else "无输出"))
    return {"ok": not failed, "enabled": done, "failed": failed}


def selftest(adb, policy: Dict, target: str = "", logger=print,
             state_path: str = "") -> Dict:
    """在真机上验证"禁用 → 生效 → 恢复"这条最危险的链路。

    只动一个包，且无论中间成败都会尝试恢复。用于回答一个具体问题：
    **这台电视禁用娱乐 App 之后，桌面和系统还正常吗？**
    """
    checks: List[Dict] = []

    def add(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})
        logger("  %s %-22s %s" % ("✅" if passed else "❌", name, detail))

    installed = _installed(adb)
    candidates = [p for p in (policy.get("targets") or [])
                  if p in installed and not _refuse(p, policy)]
    if target:
        why = _refuse(target, policy)
        if why:
            return {"ok": False, "checks": checks,
                    "error": "这个包不能作为测试目标：%s" % why}
        if target not in installed:
            return {"ok": False, "checks": checks, "error": "未安装：%s" % target}
        chosen = target
    else:
        if not candidates:
            return {"ok": False, "checks": checks,
                    "error": "没有可测目标（targets 为空、未安装或被安全规则排除）"}
        chosen = candidates[0]

    logger("测试目标：%s" % chosen)
    already_disabled = chosen in _disabled(adb)
    if already_disabled:
        add("测试前状态", False, "该包当前已被禁用，请先 focus reset")
        return {"ok": False, "checks": checks, "error": "目标已被禁用"}

    try:
        out = adb.shell("pm disable-user --user 0 %s" % chosen, 45)
        add("下发禁用", "new state: disabled" in out.lower(),
            out.splitlines()[0][:70] if out.strip() else "无输出")

        add("禁用确实生效", chosen in _disabled(adb),
            "pm list packages -d 里%s该包" % ("有" if chosen in _disabled(adb) else "没有"))

        boot = adb.shell("getprop sys.boot_completed", 15).strip()
        focus_line = adb.shell("dumpsys window windows | grep mCurrentFocus", 20).strip()
        add("系统仍正常", boot == "1" and bool(focus_line),
            "boot_completed=%s，前台=%s" % (boot or "?", focus_line[:60] or "未取到"))

        out2 = adb.shell("pm enable %s" % chosen, 45)
        add("下发恢复", "new state: enabled" in out2.lower(),
            out2.splitlines()[0][:70] if out2.strip() else "无输出")
        add("恢复确实生效", chosen not in _disabled(adb), "应已回到可启动状态")
    finally:
        # 兜底：任何一步异常都尝试恢复
        try:
            if chosen in _disabled(adb):
                adb.shell("pm enable %s" % chosen, 45)
                logger("  ↩️ 兜底恢复已执行")
        except Exception:
            pass

    ok = all(c["passed"] for c in checks) and len(checks) >= 5
    log_dir = os.path.dirname(state_path) if state_path else ".tvops"
    log_event(os.path.join(log_dir, "focus-log.jsonl"), "selftest",
              target=chosen, ok=ok)
    return {"ok": ok, "target": chosen, "checks": checks, "error": "" if ok else "有检查未通过"}


def suggest_targets(adb) -> List[Tuple[str, str]]:
    """从已安装应用里挑出"娱乐类"候选，给 init 用。返回 [(包名, 依据)]。"""
    from . import recon
    pkgs = recon.list_packages(adb)
    hints = ("video", "youku", "qiyi", "iqiyi", "tencent", "mgtv", "bilibili",
             "tv.danmaku", "douyin", "kuaishou", "game", "kid", "child", "cartoon",
             "le.com", "letv", "sohu", "pptv", "wasu", "imgo", "ktcp")
    out: List[Tuple[str, str]] = []
    for name in sorted(pkgs):
        low = name.lower()
        if any(h in low for h in hints):
            out.append((name, "名称命中娱乐关键词"))
    return out[:20]

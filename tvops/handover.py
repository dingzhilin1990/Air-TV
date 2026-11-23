"""收尾：确认没有遗留，再关掉 ADB。

为什么需要这一步
----------------
我们自己在乐视上撞过两次：

1. `http_proxy` 写进电视后忘了清，代理一停，电视就断网；
2. ADB 一直开着（5555 明文），等于把 shell 端口留在局域网上。

CleanYourTV 把这件事写成了硬规则："Close ADB afterwards"，
且必须用工具确认端口真的关了，而不是"我执行过了"。

顺序不可反：**先清残留，再关 ADB**。反了就再也连不上，只能恢复出厂。
"""
from __future__ import annotations

from typing import Dict, List

from .model import Check

# 代理为空的各种写法
_EMPTY = ("", "null", ":0", "0.0.0.0:0")


def residue(adb) -> List[Check]:
    """检查电视上有没有我们的遗留。只读。"""
    checks: List[Check] = []

    proxy = adb.shell("settings get global http_proxy", 20).strip()
    proxy_clean = proxy.lower() in _EMPTY
    checks.append(Check(
        name="系统代理已清除",
        passed=proxy_clean,
        detail="http_proxy=%s" % (proxy or "(空)"),
        hard=True,
        fix="settings put global http_proxy :0",
    ))

    enabled = adb.shell("settings get global adb_enabled", 20).strip()
    checks.append(Check(
        name="ADB 开关状态",
        passed=True,          # 只是信息项，不算失败
        detail="adb_enabled=%s（仍开着，做完后建议 tvops handover --close-adb）"
               % (enabled or "?"),
        hard=False,
        fix="settings put global adb_enabled 0",
    ))

    port = adb.shell("getprop persist.adb.tcp.port", 20).strip()
    checks.append(Check(
        name="网络 ADB 端口",
        passed=not port,
        detail="persist.adb.tcp.port=%s" % (port or "(未设置)"),
        hard=False,
        fix="setprop persist.adb.tcp.port ''（部分机型需 root，失败不致命）",
    ))

    wifi = adb.shell("settings get global adb_wifi_enabled", 20).strip()
    if wifi not in ("", "null"):
        checks.append(Check(
            name="无线调试",
            passed=wifi.strip() in ("0", "false"),
            detail="adb_wifi_enabled=%s" % wifi,
            hard=False,
            fix="settings put global adb_wifi_enabled 0",
        ))

    return checks


def close_adb(adb, yes: bool = False, keep_network: bool = False,
              logger=print) -> Dict[str, object]:
    """关闭 ADB。默认 dry-run。

    关掉之后本工具就失去远程能力，所以：
      · 必须 --yes
      · 必须先通过 residue 检查（代理未清时拒绝执行）
    """
    result: Dict[str, object] = {"ok": False, "dry_run": not yes, "steps": [], "error": ""}

    checks = residue(adb)
    blocking = [c for c in checks if c.hard and not c.passed]
    if blocking:
        result["error"] = (
            "还有遗留没清：%s。先清掉再关 ADB，否则可能再也连不上。"
            % "、".join(c.name for c in blocking)
        )
        logger("❌ " + str(result["error"]))
        for c in blocking:
            logger("   修复: " + c.fix)
        return result

    steps = [
        ("关闭无线调试", "settings put global adb_wifi_enabled 0"),
        ("关闭 ADB 总开关", "settings put global adb_enabled 0"),
    ]
    if not keep_network:
        steps.insert(1, ("清空网络 ADB 端口", "setprop persist.adb.tcp.port ''"))

    if not yes:
        logger("将执行（dry-run，加 --yes 才生效）：")
        for name, cmd in steps:
            logger("  · %s → %s" % (name, cmd))
        logger("⚠️ 执行后本机将无法再远程操作这台电视。")
        result["ok"] = True
        return result

    for name, cmd in steps:
        out = adb.shell(cmd, 30).strip()
        result["steps"].append({"step": name, "cmd": cmd, "out": out[:120]})
        logger("  · %s → %s" % (name, out or "ok"))

    final = adb.shell("settings get global adb_enabled", 20).strip()
    result["adb_enabled"] = final
    result["ok"] = final.strip() in ("0", "false")
    if result["ok"]:
        logger("✅ ADB 已关闭。请从电脑侧确认 5555 已不可达。")
    else:
        logger("⚠️ adb_enabled=%s，未能关闭（可能需要手动在设置里关）" % final)
    return result

"""命令行入口。"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
import os
import socket
import sys
import time
from typing import List, Optional

from . import (__version__, adbguide, dns, guard, handover, netblock,
               plan as plan_mod, recon, restore, sigcheck, verify)
from . import focus as focus_mod
from . import paths
from . import focus_web
from . import install as installer
from .workflows import reskin as reskin_wf
from .adb import Adb, AdbError
from .apply import apply as apply_plan
from .risk import Classifier

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = ".tvops"
DEFAULT_PROFILE = paths.generic_profile()


# ---------------- 基础工具 ----------------

def _state_path() -> str:
    return os.path.join(STATE_DIR, "state.json")


def _load_state() -> dict:
    try:
        with open(_state_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(data: dict) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        with open(_state_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _adb(args) -> Adb:
    serial = getattr(args, "serial", None) or os.environ.get("TVOPS_SERIAL") or _load_state().get("serial")
    client = Adb(adb_path=getattr(args, "adb_path", None), serial=serial)
    if not client.ensure():
        raise AdbError(
            "没有可用设备。先运行 `python -m tvops discover` 或 "
            "`python -m tvops connect <电视IP>`。"
        )
    _save_state({"serial": client.serial})
    return client


def _load_profile(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _local_ip() -> Optional[str]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.6)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return None
    finally:
        s.close()


def _port_open(ip: str, port: int, timeout: float = 0.25) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except OSError:
        return False
    finally:
        s.close()


# ---------------- 命令实现 ----------------

def cmd_discover(args) -> int:
    base = args.subnet or ""
    if not base:
        ip = _local_ip()
        if not ip:
            print("无法判断本机网段，请用 --subnet 192.168.1 指定")
            return 2
        base = ".".join(ip.split(".")[:3])
    print(f"扫描 {base}.1-254 的 {args.port} 端口 …")
    targets = [f"{base}.{i}" for i in range(1, 255)]
    found: List[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        futures = {pool.submit(_port_open, ip, args.port): ip for ip in targets}
        for fut in concurrent.futures.as_completed(futures):
            if fut.result():
                found.append(futures[fut])

    if not found:
        print("没发现开放 ADB 端口的设备。请确认电视已开启「网络/ADB 调试」且与本机同一 Wi-Fi。")
        return 1

    print("发现候选设备：")
    client = Adb(adb_path=args.adb_path)
    for ip in sorted(found):
        try:
            client.connect(ip, args.port)
            model = client.prop("ro.product.model")
            brand = client.prop("ro.product.brand")
            ver = client.prop("ro.build.version.release")
            print(f"  {ip}:{args.port}  {brand} {model}  Android {ver}")
        except AdbError as e:
            print(f"  {ip}:{args.port}  端口通但连接失败（{e}）")
    return 0


def cmd_connect(args) -> int:
    client = Adb(adb_path=args.adb_path)
    target = client.connect(args.host, args.port)
    _save_state({"serial": target})
    model = client.prop("ro.product.model")
    print(f"✅ 已连接 {target}（{model or '未知型号'}）")
    return 0


def cmd_probe(args) -> int:
    client = _adb(args)
    prof = recon.probe(client)
    print(f"型号   : {prof.brand} {prof.model}")
    print(f"系统   : Android {prof.android} (SDK {prof.sdk})")
    print(f"固件   : {prof.build}")
    print(f"桌面   : {prof.launcher or '未识别'}")
    print(f"连接   : {client.describe()}")
    props = recon.ad_props(client)
    if any(props.values()):
        print("广告属性：")
        for k, v in props.items():
            if v:
                print(f"  {k} = {v}")
    return 0


def cmd_scan(args) -> int:
    # 显式给了 --profile 就必须存在：静默回退到通用 profile 会让分级结果不可信
    profile_path = paths.profile_path(args.profile)
    if args.profile and not os.path.exists(profile_path):
        print("❌ profile 不存在：%s" % args.profile)
        print("   内置机型：%s" % ", ".join(sorted(
            os.path.splitext(f)[0] for f in os.listdir(paths.PROFILES_DIR)
            if f.endswith(".json") and not f.startswith(("launchers", "focus")))))
        return 2
    client = _adb(args)
    profile = _load_profile(profile_path) if os.path.exists(profile_path) else {}
    classifier = Classifier(profile)
    entries = recon.build_entries(client, profile, classifier, profile.get("purposes", {}))
    counts = plan_mod.summary_by_risk(entries)

    print(f"共 {len(entries)} 个包   🟢{counts['green']}  🟡{counts['yellow']}  "
          f"🔴{counts['red']}  ⛔{counts['forbidden']}")
    print(f"profile: {os.path.basename(profile_path)}")
    print("-" * 72)
    if show := {"green": args.show == "green", "yellow": args.show == "yellow"}.get(args.show):
        want = args.show
        for e in entries:
            if e.risk == want:
                flag = "/data/app" if e.updated else ""
                print(f"  {e.name:<44} {e.purpose or e.reason} {flag}")
    else:
        for e in entries:
            if e.risk in ("green", "red"):
                mark = "🟢" if e.risk == "green" else "🔴"
                print(f"  {mark} {e.name:<44} {e.purpose or e.reason}")

    if args.export:
        data = {
            "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
            "device": recon.probe(client).to_dict(),
            "packages": [e.to_dict() for e in entries],
        }
        with open(args.export, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"\n已导出扫描结果: {args.export}")
    return 0


def cmd_plan(args) -> int:
    client = _adb(args)
    profile_path = paths.profile_path(args.profile)
    profile = _load_profile(profile_path)
    classifier = Classifier(profile)
    prof = recon.probe(client, profile.get("launcher", ""))
    entries = recon.build_entries(client, profile, classifier, profile.get("purposes", {}))

    built = plan_mod.build(
        entries,
        profile_name=os.path.basename(profile_path),
        device=prof.to_dict(),
        batch=args.batch,
        include_yellow=args.include_yellow,
        force=args.force,
        dry_run=not args.execute,
    )
    print(plan_mod.render(built, entries))

    out = args.output or os.path.join(STATE_DIR, f"plan-{prof.slug() or 'device'}.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    built.save(out)
    print(f"\n计划已保存: {out}")
    if built.dry_run:
        print("这是 dry-run 计划，执行：python -m tvops apply --plan %s --yes" % out)
    return 0


def cmd_apply(args) -> int:
    # 先校验输入，再连设备：否则用户把路径写错时会看到"没有可用设备"，误导排查
    if not os.path.exists(args.plan):
        print("❌ 计划文件不存在：%s" % args.plan)
        print("   先生成：python -m tvops plan --profile profiles/<机型>.json")
        return 2
    client = _adb(args)
    built = plan_mod.Plan.load(args.plan)
    print(f"准备执行 {os.path.basename(args.plan)}："
          f"{len(built.steps)} 批 / {len(built.all_packages())} 个包")
    if not args.yes:
        print("未加 --yes，仅预览。确认后重跑并加 --yes。")
        return 0
    action = getattr(args, "action", "disable")
    print(f"动作：{'禁用（可 pm enable 秒回滚）' if action == 'disable' else '卸载（不可逆性更高）'}")
    result = apply_plan(
        client, built, yes=True,
        health_check=not args.no_health,
        launcher=built.device.get("launcher", ""),
        out_dir=STATE_DIR,
        action=action,
    )
    print(f"\n完成：成功 {result.total_ok()} 个"
          f"{'，已中止（' + result.abort_reason + '）' if result.aborted else ''}")
    return 0 if not result.aborted else 3


def cmd_verify(args) -> int:
    client = _adb(args)
    launcher = ""
    if args.profile:
        pp = paths.profile_path(args.profile)
        if os.path.exists(pp):
            launcher = _load_profile(pp).get("launcher", "")
    report = verify.run(client, launcher)
    print(report.summary())
    print("-" * 72)
    for c in report.checks:
        mark = "✅" if c.passed else ("❌" if c.hard else "⚠️ ")
        print(f"  {mark} {c.name:<14} {c.detail}")
        if not c.passed and c.fix:
            print(f"      修复: {c.fix}")
    if args.report:
        dev = recon.probe(client).to_dict()
        path = verify.save_report(report, os.path.join(STATE_DIR, "reports"), dev)
        print(f"\n诊断报告已保存（可直接贴到 Issue）: {path}")
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.ok else 3


def cmd_snapshot(args) -> int:
    if args.action == "list":
        items = restore.list_all(STATE_DIR)
        if not items:
            print("还没有快照。运行 `python -m tvops snapshot create`。")
            return 0
        for it in items:
            dev = it["device"]
            print(f"  {it['id']}  {dev.get('brand','')} {dev.get('model','')}  {it['count']} 个包")
        return 0

    client = _adb(args)
    profile_path = paths.profile_path(args.profile)
    profile = _load_profile(profile_path) if os.path.exists(profile_path) else {}
    entries = recon.build_entries(client, profile, Classifier(profile), profile.get("purposes", {}))
    prof = recon.probe(client, profile.get("launcher", ""))
    path = restore.create(client, prof, entries, STATE_DIR, mirror=args.mirror)
    print(f"✅ 快照已保存: {path}")
    if args.mirror:
        print("   已复制一份到电视 /sdcard/.tvops/（换电脑也能恢复）")
    return 0


def cmd_restore(args) -> int:
    client = _adb(args)
    path = args.snapshot
    if args.last:
        path = restore.latest_path(STATE_DIR)
        if not path:
            print("没有可用的快照。")
            return 2
    if not path:
        print("请指定 --last 或 --snapshot <id>")
        return 2
    snap = restore.load(path)

    if args.preview:
        print(f"恢复预览（快照 {snap.get('id')}，{snap.get('created_at')}）")
        print("-" * 72)
        rows = restore.preview(client, snap)
        for r in rows:
            print("  %-42s 快照=%-4s 当前=%-4s %s" % (
                r["package"], r["snapshot"], r["current"], r["action"]))
        todo = [r for r in rows if r["action"].startswith(("还原", "装回"))]
        print("\n将影响 %d 个包。确认后去掉 --preview 执行。" % len(todo))
        return 0

    print(f"还原自 {snap.get('id')}（{snap.get('created_at')}）")
    results = restore.restore(client, snap, dry_run=args.dry_run)
    ok = sum(1 for v in results.values() if v == "已还原")
    print(f"\n完成：还原 {ok} 个")
    if ok:
        print("建议重启电视：python -m tvops verify 后再决定")
    return 0


def cmd_guard(args) -> int:
    client = _adb(args)
    if args.explain:
        info = guard.explain(client, args.explain)
        print(f"包: {info['package']}")
        print(f"执行者: {info['actor'] or '未识别'}")
        print(f"下载地址: {info['url'] or '未识别'}")
        print(f"备用 IP: {info['url_ip'] or '未识别'}")
        if info["raw"]:
            print(f"原始日志: {info['raw']}")
        return 0

    path = restore.latest_path(STATE_DIR)
    if not path:
        print("没有快照，无法比对。先运行 `python -m tvops snapshot create`。")
        return 2
    snap = restore.load(path)
    drifts = guard.diff(client, snap)
    print(guard.report(drifts))
    if args.heal:
        bad = [d["package"] for d in guard.drift_only(drifts)]
        if bad:
            print("\n开始重清…")
            guard.heal(client, bad)
    return 0


def cmd_dns(args) -> int:
    print(dns.export(args.export))
    return 0


def cmd_proxy(args) -> int:
    if args.action == "serve":
        netblock.serve(args.port, args.mode)
        return 0
    client = _adb(args)
    if args.action == "apply":
        target = args.host_ip or _local_ip()
        if not target:
            print("无法判断本机 IP，请用 --host-ip 指定")
            return 2
        print("已设置电视代理: " + netblock.apply_to_device(client, target, args.port))
        print("⚠️ 代理进程必须保持运行，否则电视会断网。用完执行：tvops proxy revert")
        return 0
    print("已清除电视代理: " + netblock.revert_device(client))
    return 0


def cmd_doctor(args) -> int:
    print(f"TVOps {__version__}")
    print(f"Python {sys.version.split()[0]}")
    client = Adb(adb_path=args.adb_path)
    print(f"adb: {client.adb_path}")
    devs = client.devices()
    print(f"已连接设备: {', '.join(devs) if devs else '无'}")
    if not devs:
        return 1
    prof = recon.probe(client)
    print(f"目标: {prof.brand} {prof.model} / Android {prof.android}")

    if args.ensure_adb:
        print("\n=== 救援通道检查 ===")
        client.serial = devs[0]
        r = adbguide.ensure_rescue(client)
        for k, v in r["before"].items():
            print(f"  {k:24} = {v or '(空)'}")
        if r["actions"]:
            print("  写入: " + ", ".join(r["actions"]))
            for k, v in r["after"].items():
                print(f"  {k:24} = {v or '(空)'}")
        else:
            print("  ✅ 已是常开状态")
        if not r["ok"]:
            print("  ⚠️ 未能确保 ADB 常开：清理中途出问题会无法远程救援，建议先手动确认")
    return 0


def cmd_reskin(args) -> int:
    if args.action == "list" or not args.launcher:
        reskin_wf.render_list()
        return 0
    client = _adb(args)
    r = reskin_wf.run(
        client, args.launcher, args.variant or "", args.dry_run, args.apk or "",
        reboot_verify=getattr(args, "reboot_verify", False), state_dir=STATE_DIR)
    return 0 if r.get("ok") else 3


FOCUS_POLICY = os.path.join(STATE_DIR, "focus.json")
FOCUS_STATE = os.path.join(STATE_DIR, "focus-state.json")


def _focus_load(args):
    """返回 (policy, state_path, policy_path)；有问题返回 (None, None, None)。"""
    policy_path = getattr(args, "policy", None) or FOCUS_POLICY
    # 状态统一放 .tvops/，不要落到 profiles/ 里污染仓库
    if policy_path == FOCUS_POLICY:
        state_path = FOCUS_STATE
    else:
        stem = os.path.splitext(os.path.basename(policy_path))[0]
        state_path = os.path.join(STATE_DIR, "focus-state-%s.json" % stem)
    if not os.path.exists(policy_path):
        print("❌ 还没有配置：%s" % policy_path)
        print("   先跑：python -m tvops focus init --grade 3")
        return None, None, None
    try:
        pol = focus_mod.load_policy(policy_path)
    except (OSError, ValueError) as e:
        print("❌ 读不了策略：%s" % e)
        return None, None, None
    errs = focus_mod.validate_policy(pol)
    if errs:
        print("❌ 策略有问题：")
        for e in errs:
            print("   - " + e)
        return None, None, None
    return pol, state_path, policy_path


def _focus_bank_path(pol, override: str = "") -> str:
    p = override or (pol.get("quiz") or {}).get("bank") or ""
    return paths.focus_bank(p)


def _focus_init(args) -> int:
    policy_path = getattr(args, "policy", None) or FOCUS_POLICY
    if os.path.exists(policy_path) and not args.force:
        print("策略已存在：%s（要覆盖加 --force）" % policy_path)
        return 2

    pol = focus_mod.default_policy()
    pol["child"]["grade"] = args.grade
    if args.name:
        pol["child"]["name"] = args.name
    bank = _focus_bank_path(pol)
    if bank:
        pol["quiz"]["bank"] = bank

    targets = []
    if not args.no_device:
        try:
            client = _adb(args)
            sug = focus_mod.suggest_targets(client)
            targets = [p for p, _ in sug]
            if sug:
                print("设备上疑似娱乐应用（共 %d 个，请核对后增删）：" % len(sug))
                for p, why in sug:
                    print("   %-44s %s" % (p, why))
            else:
                print("⚠️ 没识别出娱乐应用，targets 先留空，稍后手动补")
        except AdbError as e:
            print("⚠️ 未连上设备：%s" % e)
            print("   先写一份空配置也可以，之后改 targets 即可")
    pol["targets"] = targets or ["com.example.video.one"]

    pw = args.password
    if not pw:
        import getpass
        try:
            a = getpass.getpass("设置家长密码（4 位以上）：")
            b = getpass.getpass("再输一次：")
        except (EOFError, KeyboardInterrupt):
            print("❌ 非交互环境请用 --password")
            return 2
        if a != b:
            print("❌ 两次输入不一致")
            return 2
        pw = a
    try:
        pol["password_hash"] = focus_mod.hash_password(pw)
    except ValueError as e:
        print("❌ %s" % e)
        return 2

    focus_mod.save_policy(pol, policy_path)
    print("✅ 已写入 %s" % policy_path)
    print("   targets: %s" % (", ".join(pol["targets"]) or "(空)"))
    print("   配额 %d 分钟/天，每次答题放行 %d 分钟，每日最多 %d 次"
          % (pol["daily_budget_minutes"], pol["unlock_minutes"], pol["max_unlocks_per_day"]))
    print("   下一步：python -m tvops focus status")
    return 0


def _focus_status(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    now = datetime.datetime.now()
    st = focus_mod.roll_day(focus_mod.load_state(state_path), now)
    d = focus_mod.decide(pol, st, now)

    used = int(st.get("used_seconds", 0))
    budget = int(pol.get("daily_budget_minutes", 0)) * 60
    print("阶段      : %s" % ("已限制" if st.get("phase") == focus_mod.PHASE_LOCKED else "放行"))
    print("当前判定  : %s（%s）" % ("可看" if d.allowed else "限制", d.reason))
    print("说明      : %s" % d.detail)
    print("时段内    : %s" % ("是" if focus_mod.in_window(pol["windows"], now) else "否"))
    print("今日用量  : %d 分 / %d 分，剩余 %d 分"
          % (used // 60, budget // 60, max(0, budget - used) // 60))
    print("解锁次数  : %d / %d" % (int(st.get("unlocks_today", 0)),
                                 int(pol.get("max_unlocks_per_day", 3))))
    if st.get("unlock_until"):
        print("放行到期  : %s" % st["unlock_until"])
    if not focus_mod.in_window(pol["windows"], now):
        print("下次时段  : %s" % (focus_mod.next_window_start(pol["windows"], now) or "未知"))
    return 0


def _focus_lock(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    if not args.yes:
        print("将禁用这些应用：")
        for p in pol["targets"]:
            print("   " + p)
        print("\n加 --yes 执行（可随时 tvops focus reset 恢复）")
        return 0
    client = _adb(args)
    res = focus_mod.lock(client, pol, state_path=state_path)
    st = focus_mod.load_state(state_path)
    focus_mod.mark_locked(st, state_path, "manual")
    print("\n已禁用 %d 个，跳过 %d 个，失败 %d 个"
          % (len(res["locked"]), len(res["skipped"]), len(res["failed"])))
    return 0 if res["ok"] else 3


def _focus_unlock(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    bank_path = _focus_bank_path(pol, args.bank or "")
    if not bank_path or not os.path.exists(bank_path):
        print("❌ 题库不存在：%s（先跑 focus bank 检查，或改策略里的 quiz.bank）" % bank_path)
        return 2
    try:
        bank = focus_mod.load_bank(bank_path)
    except ValueError as e:
        print("❌ 题库读不了：%s" % e)
        return 2

    cfg = pol.get("quiz") or {}
    n = int(cfg.get("questions", 3))
    ratio = float(cfg.get("pass_ratio", 0.6))
    grade = int((pol.get("child") or {}).get("grade", 3))
    qs = focus_mod.pick_questions(bank, grade, n)

    print("答对 %d 题里的 %d 题，可放行 %d 分钟。"
          % (len(qs), max(1, int(round(len(qs) * ratio))), pol["unlock_minutes"]))
    answers = []
    for i, q in enumerate(qs):
        print("\n第 %d 题：%s" % (i + 1, q.get("q")))
        opts = q.get("options") or []
        for j, o in enumerate(opts):
            print("   %d) %s" % (j + 1, o))
        try:
            raw = input("答案 1-%d（回车跳过）: " % len(opts)).strip()
        except EOFError:
            raw = ""
        answers.append(int(raw) - 1 if raw.isdigit() and 1 <= int(raw) <= len(opts) else -1)

    passed, correct, details = focus_mod.grade_answers(qs, answers, ratio)
    print("\n结果：答对 %d / %d" % (correct, len(qs)))
    for d in details:
        if not d["ok"]:
            print("   ✗ %s → 正确答案：%s" % (d["q"], (qs[0].get("options") or [""])[d["answer"]]
                                            if d["answer"] < len(qs[0].get("options") or []) else d["answer"]))
            if d.get("explain"):
                print("     %s" % d["explain"])

    if not passed:
        print("\n未通过，不放行。再来一次：python -m tvops focus unlock")
        return 3

    client = _adb(args)
    res = focus_mod.unlock(client, pol, args.minutes or pol["unlock_minutes"],
                           focus_mod.load_state(state_path), state_path)
    if not res["ok"]:
        print("\n⛔ %s" % (res.get("error") or "解锁失败"))
        return 3
    print("\n✅ 已放行到 %s" % res["unlock_until"][11:16])
    return 0


def _focus_serve(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    client = _adb(args)
    focus_web.serve(client, pol, state_path, port=args.port, bind=args.bind or "")
    return 0


def _focus_watch(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    client = _adb(args)
    interval = max(5, int(args.interval))
    print("Focus 守护：每 %d 秒检查一次，Ctrl+C 结束" % interval)
    last_reason = ""
    try:
        while True:
            now = datetime.datetime.now()
            st = focus_mod.roll_day(focus_mod.load_state(state_path), now)
            d = focus_mod.decide(pol, st, now)

            if d.allowed and d.counting:
                st["used_seconds"] = int(st.get("used_seconds", 0)) + interval
                focus_mod.save_state(st, state_path)

            if not d.allowed and st.get("phase") != focus_mod.PHASE_LOCKED:
                print("[%s] %s → 上锁" % (now.strftime("%H:%M:%S"), d.reason))
                focus_mod.lock(client, pol, state_path=state_path)
                st = focus_mod.load_state(state_path)
                focus_mod.mark_locked(st, state_path, d.reason)
            elif d.allowed and st.get("phase") == focus_mod.PHASE_LOCKED:
                st["phase"] = focus_mod.PHASE_UNLOCKED
                focus_mod.save_state(st, state_path)

            if d.reason != last_reason:
                print("[%s] %s（%s）" % (now.strftime("%H:%M:%S"), d.reason, d.detail))
                last_reason = d.reason
            time.sleep(interval)
    except KeyboardInterrupt:
        st = focus_mod.load_state(state_path)
        print("\n已停止。当前阶段：%s（已用 %d 分）"
              % (st.get("phase"), int(st.get("used_seconds", 0)) // 60))
    return 0


def _focus_reset(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    if not args.yes:
        print("将恢复这些应用（pm enable）：")
        for p in pol["targets"]:
            print("   " + p)
        print("\n并清零今日状态。加 --yes 执行。")
        return 0
    client = _adb(args)
    res = focus_mod.restore_all(client, pol)
    st = focus_mod.load_state(state_path)
    st.update({"phase": focus_mod.PHASE_UNLOCKED, "used_seconds": 0,
               "unlocks_today": 0, "unlock_until": "", "locked_at": "",
               "last_reason": "reset"})
    focus_mod.save_state(st, state_path)
    print("\n✅ 已恢复 %d 个，失败 %d 个" % (len(res["enabled"]), len(res["failed"])))
    return 0 if res["ok"] else 3


def _focus_bank(args) -> int:
    pol = None
    policy_path = getattr(args, "policy", None) or FOCUS_POLICY
    if os.path.exists(policy_path):
        try:
            pol = focus_mod.load_policy(policy_path)
        except (OSError, ValueError):
            pol = None
    path = (args.bank or (_focus_bank_path(pol) if pol else "")
            or paths.focus_bank())
    if not os.path.exists(path):
        print("❌ 题库不存在：%s" % path)
        return 2
    try:
        items = focus_mod.load_bank(path)
    except ValueError as e:
        print("❌ %s" % e)
        return 2
    errs = focus_mod.validate_bank(items)
    print("题库：%s" % path)
    print("题数：%d" % len(items))
    if errs:
        print("发现 %d 个问题：" % len(errs))
        for e in errs[:20]:
            print("   - " + e)
        return 3
    by_grade = {}
    for it in items:
        by_grade[it.get("grade")] = by_grade.get(it.get("grade"), 0) + 1
    print("年级分布：" + "，".join("%d 年级 %d 题" % (g, c) for g, c in sorted(by_grade.items())))
    print("✅ 格式正确")
    return 0


def _focus_password(args) -> int:
    policy_path = getattr(args, "policy", None) or FOCUS_POLICY
    if not os.path.exists(policy_path):
        print("❌ 还没有配置：%s" % policy_path)
        return 2
    pol = focus_mod.load_policy(policy_path)
    pw = args.password
    if not pw:
        import getpass
        try:
            a = getpass.getpass("新的家长密码（4 位以上）：")
            b = getpass.getpass("再输一次：")
        except (EOFError, KeyboardInterrupt):
            print("❌ 非交互环境请用 --password")
            return 2
        if a != b:
            print("❌ 两次输入不一致")
            return 2
        pw = a
    try:
        pol["password_hash"] = focus_mod.hash_password(pw)
    except ValueError as e:
        print("❌ %s" % e)
        return 2
    focus_mod.save_policy(pol, policy_path)
    print("✅ 家长密码已更新")
    return 0


def _focus_selftest(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    if not args.yes:
        print("会在真机上禁用**一个**目标应用并立即恢复，用来确认这台电视能不能用 focus。")
        print("其它应用不受影响；中间任何一步异常都会兜底恢复。")
        print("\n加 --yes 执行。")
        return 0
    client = _adb(args)
    print("自检中（禁用 → 复读 → 查系统 → 恢复）…")
    res = focus_mod.selftest(client, pol, target=args.target or "",
                             state_path=state_path)
    print()
    if res["ok"]:
        print("✅ 自检通过：这台电视可以正常使用 focus")
        return 0
    print("❌ 自检未通过：%s" % res.get("error"))
    print("   先跑 `focus reset --yes` 确认全部恢复，再排查是哪一步不成立")
    return 3


def cmd_focus(args) -> int:
    table = {
        "init": _focus_init, "status": _focus_status, "lock": _focus_lock,
        "unlock": _focus_unlock, "serve": _focus_serve, "watch": _focus_watch,
        "reset": _focus_reset, "bank": _focus_bank, "password": _focus_password,
        "selftest": _focus_selftest,
    }
    fn = table.get(args.action)
    if not fn:
        print("未知动作：%s" % args.action)
        return 2
    return fn(args)


def cmd_install(args) -> int:
    if not os.path.isfile(args.apk):
        print("❌ APK 不存在：%s" % args.apk)
        return 2
    client = _adb(args)
    r = installer.install_apk(client, args.apk, grant=not args.no_grant,
                              state_dir=STATE_DIR)
    if not r.get("ok"):
        return 3
    print()
    print(installer.post_install_hint(str(r.get("package", ""))))
    return 0


def cmd_sig(args) -> int:
    client = _adb(args)
    r = sigcheck.verify_or_record(client, args.package, STATE_DIR,
                                  expected=args.expect or "")
    mark = {"ok": "✅", "new": "📌", "changed": "⛔", "unknown": "⚠️ "}.get(r["status"], "·")
    print(f"{mark} {r['package']}")
    print(f"   指纹: {r['fingerprint'] or '(读不到)'}")
    if r["expected"]:
        print(f"   期望: {r['expected']}")
    print(f"   {r['message']}")
    return 0 if r["status"] in ("ok", "new") else 3


def cmd_handover(args) -> int:
    client = _adb(args)
    checks = handover.residue(client)
    print("收尾检查")
    print("-" * 72)
    for c in checks:
        print(f"  {'✅' if c.passed else ('❌' if c.hard else '⚠️ ')} "
              f"{c.name:<12} {c.detail}")
        if not c.passed and c.fix:
            print(f"      修复: {c.fix}")

    if args.close_adb:
        print()
        r = handover.close_adb(client, yes=args.yes, keep_network=args.keep_network)
        return 0 if r.get("ok") else 3

    if any(c.hard and not c.passed for c in checks):
        print("\n⚠️ 有遗留未清，先清掉再考虑关 ADB（顺序反了可能再也连不上）。")
        return 3
    print("\n✅ 没有遗留。收工前可加 --close-adb 关掉 ADB 通道。")
    return 0


def cmd_adb_guide(args) -> int:
    brand, model = args.brand or "", args.model or ""
    if not brand:
        try:
            client = _adb(args)
            prof = recon.probe(client)
            brand, model = prof.brand, prof.model
        except AdbError:
            pass
    print(adbguide.render(brand, model))
    return 0


# ---------------- 解析器 ----------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tvops",
        description="TVOps — Android TV 治理控制台（无 root · 可计划 · 可验证 · 可还原）",
    )
    p.add_argument("--version", action="version", version=f"tvops {__version__}")
    p.add_argument("--serial", help="设备序列号或 IP:端口")
    p.add_argument("--adb", dest="adb_path", help="adb 可执行文件路径")

    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("discover", help="扫描局域网内开放 ADB 的电视")
    d.add_argument("--subnet", help="网段前缀，如 192.168.1")
    d.add_argument("--port", type=int, default=5555)
    d.set_defaults(func=cmd_discover)

    c = sub.add_parser("connect", help="连接指定电视")
    c.add_argument("host")
    c.add_argument("--port", type=int, default=5555)
    c.set_defaults(func=cmd_connect)

    pr = sub.add_parser("probe", help="读取设备指纹与广告属性")
    pr.set_defaults(func=cmd_probe)

    s = sub.add_parser("scan", help="扫描包并按风险分级（只读）")
    s.add_argument("--profile", help="机型 profile（JSON）")
    s.add_argument("--export", help="把扫描结果导出为 JSON（可作为新 profile 起点）")
    s.add_argument("--show", choices=["green", "yellow"], help="只列某一级")
    s.set_defaults(func=cmd_scan)

    pl = sub.add_parser("plan", help="生成变更计划（默认 dry-run）")
    pl.add_argument("--profile", help="机型 profile（JSON）")
    pl.add_argument("--batch", type=int, default=5, help="每批包数，默认 5")
    pl.add_argument("--include-yellow", action="store_true", help="包含黄色（功能类）包")
    pl.add_argument("--force", action="store_true", help="包含红色（高风险）包")
    pl.add_argument("--execute", action="store_true", help="生成可执行计划（非 dry-run）")
    pl.add_argument("-o", "--output", help="计划保存路径")
    pl.set_defaults(func=cmd_plan)

    ap = sub.add_parser("apply", help="执行计划（分批 + 健康门禁 + 失败回滚）")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--yes", action="store_true", help="确认执行")
    ap.add_argument("--no-health", action="store_true", help="跳过批间健康检查（不建议）")
    ap.add_argument("--action", choices=["disable", "uninstall"], default="disable",
                    help="disable=禁用（默认，pm enable 可秒回滚）；uninstall=卸载（更彻底但更难还原）")
    ap.set_defaults(func=cmd_apply)

    v = sub.add_parser("verify", help="健康检查")
    v.add_argument("--profile", help="用 profile 里的 launcher 做判据")
    v.add_argument("--json", action="store_true")
    v.add_argument("--report", action="store_true",
                   help="保存 Markdown 诊断报告到 .tvops/reports/")
    v.set_defaults(func=cmd_verify)

    sn = sub.add_parser("snapshot", help="快照")
    sn.add_argument("action", choices=["create", "list"])
    sn.add_argument("--profile")
    sn.add_argument("--mirror", action="store_true",
                    help="同时复制一份到电视 /sdcard/.tvops/")
    sn.set_defaults(func=cmd_snapshot)

    rs = sub.add_parser("restore", help="按快照还原（两步法）")
    rs.add_argument("--last", action="store_true")
    rs.add_argument("--snapshot", help="快照路径或 ID")
    rs.add_argument("--preview", action="store_true", help="只预览将影响哪些包，不执行")
    rs.add_argument("--dry-run", action="store_true")
    rs.set_defaults(func=cmd_restore)

    g = sub.add_parser("guard", help="检测/处理包被静默装回")
    g.add_argument("--explain", metavar="PKG", help="定位某个包是谁装回来的")
    g.add_argument("--heal", action="store_true", help="重清漂移的包")
    g.set_defaults(func=cmd_guard)

    dn = sub.add_parser("dns", help="导出网关阻断规则")
    dn.add_argument("--export", default="adguard",
                    choices=["adguard", "hosts", "router", "json"])
    dn.set_defaults(func=cmd_dns)

    px = sub.add_parser("proxy", help="本机 HTTP 代理：设备无 root 时的网络层拦截")
    px.add_argument("action", choices=["serve", "apply", "revert"],
                    help="serve 起代理 / apply 让电视走代理 / revert 清除")
    px.add_argument("--mode", choices=["observe", "block"], default="block",
                    help="observe 只记录，block 拦截广告域名")
    px.add_argument("--port", type=int, default=8889)
    px.add_argument("--host-ip", help="本机在电视所在网段的 IP（默认自动探测）")
    px.set_defaults(func=cmd_proxy)

    dr = sub.add_parser("doctor", help="环境与连接自检")
    dr.add_argument("--ensure-adb", action="store_true",
                    help="检查并恢复 ADB 常开（救援通道），清理前建议先跑")
    dr.set_defaults(func=cmd_doctor)

    rk = sub.add_parser("reskin", help="换桌面：安装 + 设 Home + 三层验收")
    rk.add_argument("action", nargs="?", default="list", choices=["list", "install"])
    rk.add_argument("--launcher", help="桌面 key，见 tvops reskin list")
    rk.add_argument("--variant", default="", help="standard / guard / lite")
    rk.add_argument("--apk", help="本地 APK 路径（跳过下载）")
    rk.add_argument("--dry-run", action="store_true", help="只显示将执行的步骤")
    rk.add_argument("--reboot-verify", action="store_true",
                    help="装完重启一次，确认 Home 和 ADB 都回来（CVTE 板卡必加）")
    rk.set_defaults(func=cmd_reskin)

    fo = sub.add_parser("focus", help="儿童模式：限时 + 答题解锁（不装 TV 端 App）")
    fo.add_argument("action", nargs="?", default="status",
                    choices=["init", "status", "lock", "unlock", "serve",
                             "watch", "reset", "bank", "password", "selftest"])
    fo.add_argument("--policy", help="策略文件，默认 .tvops/focus.json")
    fo.add_argument("--grade", type=int, default=3, help="孩子年级 1-6（init 用）")
    fo.add_argument("--name", help="孩子称呼（init 用）")
    fo.add_argument("--password", help="家长密码（不给则交互输入）")
    fo.add_argument("--force", action="store_true", help="覆盖已有策略（init 用）")
    fo.add_argument("--no-device", action="store_true", help="不连设备，只写空配置")
    fo.add_argument("--yes", action="store_true", help="确认执行 lock / reset")
    fo.add_argument("--port", type=int, default=8890, help="答题页端口")
    fo.add_argument("--bind", default="", help="绑定网卡，默认自动取局域网 IP")
    fo.add_argument("--interval", type=int, default=30, help="watch 检查间隔（秒）")
    fo.add_argument("--bank", help="题库路径（unlock / bank 用）")
    fo.add_argument("--target", help="selftest 指定测试包（默认取第一个可用 target）")
    fo.add_argument("--minutes", type=int, default=0, help="本次放行分钟数（默认取策略）")
    fo.set_defaults(func=cmd_focus)

    ins = sub.add_parser("install", help="安装任意 APK（非桌面：儿童防沉迷 / 播放器 / 投屏）")
    ins.add_argument("--apk", required=True, help="本地 APK 路径")
    ins.add_argument("--no-grant", action="store_true", help="不自动授予运行时权限")
    ins.set_defaults(func=cmd_install)

    sg = sub.add_parser("sig", help="签名指纹：核对/锁定 APK 来源")
    sg.add_argument("--package", required=True, help="包名")
    sg.add_argument("--expect", help="期望指纹（与上游公布值对比）")
    sg.set_defaults(func=cmd_sig)

    ho = sub.add_parser("handover", help="收尾：检查遗留，必要时关闭 ADB")
    ho.add_argument("--close-adb", action="store_true",
                    help="关闭 ADB（之后本机将无法再远程操作这台电视）")
    ho.add_argument("--keep-network", action="store_true",
                    help="保留 persist.adb.tcp.port 设置")
    ho.add_argument("--yes", action="store_true", help="确认执行")
    ho.set_defaults(func=cmd_handover)

    ag = sub.add_parser("adb-guide", help="ADB 开启指南（含入口被隐藏时的 9 种路径）")
    ag.add_argument("--brand", help="品牌：xiaomi/tcl/sony/letv/hisense")
    ag.add_argument("--model", help="型号，仅用于显示")
    ag.set_defaults(func=cmd_adb_guide)

    return p


def main(argv: Optional[List[str]] = None) -> int:
    # Windows 下把输出重定向到文件时，默认编码可能是 cp936，emoji 会抛
    # UnicodeEncodeError。仅在非交互（重定向/管道）时强制 UTF-8，不动控制台。
    try:
        if not sys.stdout.isatty():
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except AdbError as e:
        print(f"❌ {e}")
        return 2
    except FileNotFoundError as e:
        print(f"❌ 文件不存在: {e}")
        return 2
    except KeyboardInterrupt:
        print("\n已中断")
        return 130

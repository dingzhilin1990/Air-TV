"""命令行入口。"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import getpass
import json
import os
import socket
import sys
import time
from typing import List, Optional, Tuple

from . import (
    __version__,
    adbguide,
    console,
    dns,
    focus_web,
    guard,
    handover,
    netblock,
    paths,
    recon,
    restore,
    sigcheck,
    verify,
)
from . import focus as focus_mod
from . import install as installer
from . import plan as plan_mod
from .adb import Adb, AdbError, describe_state
from .apply import apply as apply_plan
from .risk import Classifier
from .workflows import reskin as reskin_wf

STATE_DIR = ".airtv"
POLICY = os.path.join(STATE_DIR, "focus.json")
PSTATE = os.path.join(STATE_DIR, "focus-state.json")


def _ask_password(label: str):
    """交互式输入两次密码。非交互环境或两次不一致返回 None。"""
    try:
        a = getpass.getpass("%s（4 位以上）：" % label)
        b = getpass.getpass("再输一次：")
    except (EOFError, KeyboardInterrupt):
        print("❌ 非交互环境请用 --password")
        return None
    if a != b:
        print("❌ 两次输入不一致")
        return None
    return a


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
    serial = (getattr(args, "serial", None) or os.environ.get("AIRTV_SERIAL")
              or _load_state().get("serial"))
    client = Adb(adb_path=getattr(args, "adb_path", None), serial=serial)
    client.ensure()          # 失败时抛 AdbError，消息里已含原因与下一步
    _save_state({"serial": client.serial})
    return client


def _device_profile(args) -> Tuple[Adb, dict, str]:
    """连设备并加载 profile；显式 --profile 不存在时报错，不静默回退。"""
    path = paths.profile_path(args.profile)
    if args.profile and not os.path.exists(path):
        names = sorted(os.path.splitext(f)[0] for f in os.listdir(paths.PROFILES_DIR)
                       if f.endswith(".json") and not f.startswith(("launchers", "focus")))
        raise AdbError(f"profile 不存在：{args.profile}（内置：{', '.join(names)}）")
    profile = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            profile = json.load(f)
    return _adb(args), profile, path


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


# ---------------- 命令 ----------------

def cmd_discover(args) -> int:
    base = args.subnet or ""
    if not base:
        ip = _local_ip()
        if not ip:
            print("无法判断本机网段，请用 --subnet 192.168.1 指定")
            return 2
        base = ".".join(ip.split(".")[:3])
    print(f"扫描 {base}.1-254 的 {args.port} 端口 …")
    found: List[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        futs = {pool.submit(_port_open, f"{base}.{i}", args.port): f"{base}.{i}"
                for i in range(1, 255)}
        for fut in concurrent.futures.as_completed(futs):
            if fut.result():
                found.append(futs[fut])
    if not found:
        print("没发现开放 ADB 端口的设备。确认电视已开「网络/ADB 调试」且同一 Wi-Fi。")
        return 1
    print("发现候选设备：")
    client = Adb(adb_path=args.adb_path)
    for ip in sorted(found):
        try:
            client.connect(ip, args.port)
            print(f"  {ip}:{args.port}  {client.prop('ro.product.brand')} "
                  f"{client.prop('ro.product.model')}  Android {client.prop('ro.build.version.release')}")
        except AdbError as e:
            print(f"  {ip}:{args.port}  端口通但连接失败（{e}）")
    return 0


def cmd_connect(args) -> int:
    client = Adb(adb_path=args.adb_path)
    target = client.connect(args.host, args.port)
    _save_state({"serial": target})
    print(f"✅ 已连接 {target}（{client.prop('ro.product.model') or '未知型号'}）")
    return 0


def cmd_probe(args) -> int:
    client = _adb(args)
    p = recon.probe(client)
    print(f"型号   : {p.brand} {p.model}\n系统   : Android {p.android} (SDK {p.sdk})"
          f"\n固件   : {p.build}\n桌面   : {p.launcher or '未识别'}\n连接   : {client.describe()}")
    props = {k: v for k, v in recon.ad_props(client).items() if v}
    if props:
        print("广告属性：\n" + "\n".join(f"  {k} = {v}" for k, v in props.items()))
    return 0


def cmd_scan(args) -> int:
    client, profile, path = _device_profile(args)
    entries = recon.build_entries(client, profile, Classifier(profile),
                                  profile.get("purposes", {}))
    c = plan_mod.summary_by_risk(entries)
    print(f"共 {len(entries)} 个包   🟢{c['green']}  🟡{c['yellow']}  "
          f"🔴{c['red']}  ⛔{c['forbidden']}\nprofile: {os.path.basename(path)}\n" + "-" * 72)
    for e in entries:
        if args.show:
            if e.risk != args.show:
                continue
        elif e.risk not in ("green", "red"):
            continue
        mark = {"green": "🟢", "red": "🔴"}.get(e.risk, "  ")
        print(f"  {mark} {e.name:<44} {e.purpose or e.reason}"
              f"{' /data/app' if e.updated else ''}")
    if args.export:
        data = {"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "device": recon.probe(client).to_dict(),
                "packages": [e.to_dict() for e in entries]}
        with open(args.export, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"\n已导出扫描结果: {args.export}")
    return 0


def cmd_plan(args) -> int:
    client, profile, path = _device_profile(args)
    prof = recon.probe(client, profile.get("launcher", ""))
    entries = recon.build_entries(client, profile, Classifier(profile),
                                  profile.get("purposes", {}))
    built = plan_mod.build(entries, profile_name=os.path.basename(path),
                           device=prof.to_dict(), batch=args.batch,
                           include_yellow=args.include_yellow, force=args.force,
                           dry_run=not args.execute)
    print(plan_mod.render(built, entries))
    out = args.output or os.path.join(STATE_DIR, f"plan-{prof.slug() or 'device'}.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    built.save(out)
    print(f"\n计划已保存: {out}")
    if built.dry_run:
        print(f"这是 dry-run 计划，执行：airtv apply --plan {out} --yes")
    return 0


def cmd_apply(args) -> int:
    if not os.path.exists(args.plan):
        print(f"❌ 计划文件不存在：{args.plan}\n   先生成：airtv plan --profile <机型>")
        return 2
    client = _adb(args)
    built = plan_mod.Plan.load(args.plan)
    print(f"准备执行 {os.path.basename(args.plan)}："
          f"{len(built.steps)} 批 / {len(built.all_packages())} 个包")
    if not args.yes:
        print("未加 --yes，仅预览。确认后重跑并加 --yes。")
        return 0
    print("动作：" + ("禁用（可 pm enable 秒回滚）" if args.action == "disable"
                    else "卸载（不可逆性更高）"))
    r = apply_plan(client, built, yes=True, health_check=not args.no_health,
                   launcher=built.device.get("launcher", ""), out_dir=STATE_DIR,
                   action=args.action)
    print(f"\n完成：成功 {r.total_ok()} 个" +
          (f"，已中止（{r.abort_reason}）" if r.aborted else ""))
    return 0 if not r.aborted else 3


def cmd_verify(args) -> int:
    client = _adb(args)
    launcher = ""
    if args.profile:
        pp = paths.profile_path(args.profile)
        if os.path.exists(pp):
            with open(pp, encoding="utf-8") as f:
                launcher = json.load(f).get("launcher", "")
    report = verify.run(client, launcher)
    print(report.summary() + "\n" + "-" * 72)
    for c in report.checks:
        print(f"  {'✅' if c.passed else ('❌' if c.hard else '⚠️ ')} {c.name:<14} {c.detail}")
        if not c.passed and c.fix:
            print(f"      修复: {c.fix}")
    if args.report:
        path = verify.save_report(report, os.path.join(STATE_DIR, "reports"),
                                  recon.probe(client).to_dict())
        print(f"\n诊断报告已保存（可直接贴到 Issue）: {path}")
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.ok else 3


def cmd_snapshot(args) -> int:
    if args.action == "list":
        items = restore.list_all(STATE_DIR)
        if not items:
            print("还没有快照。运行 `airtv snapshot create`。")
            return 0
        for it in items:
            d = it["device"]
            print(f"  {it['id']}  {d.get('brand','')} {d.get('model','')}  {it['count']} 个包")
        return 0
    client, profile, _ = _device_profile(args)
    entries = recon.build_entries(client, profile, Classifier(profile),
                                  profile.get("purposes", {}))
    prof = recon.probe(client, profile.get("launcher", ""))
    path = restore.create(client, prof, entries, STATE_DIR, mirror=args.mirror)
    print(f"✅ 快照已保存: {path}")
    if args.mirror:
        print("   已复制一份到电视 /sdcard/.airtv/（换电脑也能恢复）")
    return 0


def cmd_restore(args) -> int:
    client = _adb(args)
    path = restore.latest_path(STATE_DIR) if args.last else args.snapshot
    if not path:
        print("没有可用的快照。" if args.last else "请指定 --last 或 --snapshot <id>")
        return 2
    snap = restore.load(path)
    if args.preview:
        print(f"恢复预览（快照 {snap.get('id')}，{snap.get('created_at')}）\n" + "-" * 72)
        rows = restore.preview(client, snap)
        for r in rows:
            print("  %-42s 快照=%-4s 当前=%-4s %s"
                  % (r["package"], r["snapshot"], r["current"], r["action"]))
        todo = [r for r in rows if r["action"].startswith(("还原", "装回"))]
        print(f"\n将影响 {len(todo)} 个包。确认后去掉 --preview 执行。")
        return 0
    print(f"还原自 {snap.get('id')}（{snap.get('created_at')}）")
    results = restore.restore(client, snap, dry_run=args.dry_run)
    ok = sum(1 for v in results.values() if v == "已还原")
    print(f"\n完成：还原 {ok} 个")
    if ok:
        print("建议重启电视：airtv verify 后再决定")
    return 0


def cmd_guard(args) -> int:
    client = _adb(args)
    if args.explain:
        i = guard.explain(client, args.explain)
        print(f"包: {i['package']}\n执行者: {i['actor'] or '未识别'}"
              f"\n下载地址: {i['url'] or '未识别'}\n备用 IP: {i['url_ip'] or '未识别'}")
        if i["raw"]:
            print(f"原始日志: {i['raw']}")
        return 0
    path = restore.latest_path(STATE_DIR)
    if not path:
        print("没有快照，无法比对。先运行 `airtv snapshot create`。")
        return 2
    drifts = guard.diff(client, restore.load(path))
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
        print("⚠️ 代理进程必须保持运行，否则电视会断网。用完执行：airtv proxy revert")
        return 0
    print("已清除电视代理: " + netblock.revert_device(client))
    return 0


def cmd_doctor(args) -> int:
    client = Adb(adb_path=args.adb_path)
    print(f"Air-TV {__version__}\nPython {sys.version.split()[0]}\nadb: {client.adb_path}")
    try:
        detailed = client.detailed_devices()
    except AdbError as e:
        print(f"❌ {e}")
        return 2
    if detailed:
        print("设备：")
        for d in detailed:
            print("  " + describe_state(d).replace("\n", "\n  "))
    else:
        print("设备：无")
    devs = [d.serial for d in detailed if d.online]
    if not devs:
        print("  先用 airtv connect <电视IP>，或看 airtv adb-guide")
        return 1
    if not client.serial:
        client.serial = devs[0]
    p = recon.probe(client)
    print(f"目标: {p.brand} {p.model} / Android {p.android}")
    if args.ensure_adb:
        print("\n=== 救援通道检查 ===")
        client.serial = devs[0]
        r = adbguide.ensure_rescue(client)
        print("\n".join(f"  {k:24} = {v or '(空)'}" for k, v in r["before"].items()))
        if r["actions"]:
            print("  写入: " + ", ".join(r["actions"]))
            print("\n".join(f"  {k:24} = {v or '(空)'}" for k, v in r["after"].items()))
        else:
            print("  ✅ 已是常开状态")
        if not r["ok"]:
            print("  ⚠️ 未能确保 ADB 常开：清理中途出问题会无法远程救援，建议先手动确认")
    return 0


def cmd_reskin(args) -> int:
    if args.action == "list" or not args.launcher:
        reskin_wf.render_list()
        return 0
    r = reskin_wf.run(_adb(args), args.launcher, args.variant or "", args.dry_run,
                      args.apk or "", reboot_verify=args.reboot_verify, state_dir=STATE_DIR)
    return 0 if r.get("ok") else 3


def cmd_sig(args) -> int:
    r = sigcheck.verify_or_record(_adb(args), args.package, STATE_DIR, expected=args.expect or "")
    mark = {"ok": "✅", "new": "📌", "changed": "⛔", "unknown": "⚠️ "}.get(r["status"], "·")
    print(f"{mark} {r['package']}\n   指纹: {r['fingerprint'] or '(读不到)'}")
    if r["expected"]:
        print(f"   期望: {r['expected']}")
    print(f"   {r['message']}")
    return 0 if r["status"] in ("ok", "new") else 3


def cmd_handover(args) -> int:
    client = _adb(args)
    checks = handover.residue(client)
    print("收尾检查\n" + "-" * 72)
    for c in checks:
        print(f"  {'✅' if c.passed else ('❌' if c.hard else '⚠️ ')} {c.name:<12} {c.detail}")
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
            p = recon.probe(_adb(args))
            brand, model = p.brand, p.model
        except AdbError:
            pass
    print(adbguide.render(brand, model))
    return 0


def cmd_install(args) -> int:
    if not os.path.isfile(args.apk):
        print(f"❌ APK 不存在：{args.apk}")
        return 2
    r = installer.install_apk(_adb(args), args.apk, grant=not args.no_grant, state_dir=STATE_DIR)
    if not r.get("ok"):
        return 3
    print("\n" + installer.post_install_hint(str(r.get("package", ""))))
    return 0


# ---------------- focus ----------------

def _focus_load(args):
    policy_path = getattr(args, "policy", None) or POLICY
    if policy_path == POLICY:
        state_path = PSTATE
    else:
        stem = os.path.splitext(os.path.basename(policy_path))[0]
        state_path = os.path.join(STATE_DIR, f"focus-state-{stem}.json")
    if not os.path.exists(policy_path):
        print(f"❌ 还没有配置：{policy_path}\n   先跑：airtv focus init --grade 3")
        return None, None, None
    try:
        pol = focus_mod.load_policy(policy_path)
    except (OSError, ValueError) as e:
        print(f"❌ 读不了策略：{e}")
        return None, None, None
    errs = focus_mod.validate_policy(pol)
    if errs:
        print("❌ 策略有问题：\n" + "\n".join("   - " + e for e in errs))
        return None, None, None
    return pol, state_path, policy_path


def _focus_bank(pol, override: str = "") -> str:
    return paths.focus_bank(override or (pol.get("quiz") or {}).get("bank") or "")


def _focus_init(args) -> int:
    policy_path = getattr(args, "policy", None) or POLICY
    if os.path.exists(policy_path) and not args.force:
        print(f"策略已存在：{policy_path}（要覆盖加 --force）")
        return 2
    pol = focus_mod.default_policy()
    pol["child"]["grade"] = args.grade
    if args.name:
        pol["child"]["name"] = args.name
    bank = _focus_bank(pol)
    if bank:
        pol["quiz"]["bank"] = bank
    targets = []
    if not args.no_device:
        try:
            sug = focus_mod.suggest_targets(_adb(args))
            targets = [p for p, _ in sug]
            if sug:
                print(f"设备上疑似娱乐应用（共 {len(sug)} 个，请核对后增删）：")
                for p, why in sug:
                    print(f"   {p:<44} {why}")
            else:
                print("⚠️ 没识别出娱乐应用，targets 先留空，稍后手动补")
        except AdbError as e:
            print(f"⚠️ 未连上设备：{e}\n   先写一份空配置也可以，之后改 targets 即可")
    pol["targets"] = targets or ["com.example.video.one"]
    pw = args.password
    if not pw:
        pw = _ask_password("设置家长密码")
        if pw is None:
            return 2
    try:
        pol["password_hash"] = focus_mod.hash_password(pw)
    except ValueError as e:
        print(f"❌ {e}")
        return 2
    focus_mod.save_policy(pol, policy_path)
    print(f"✅ 已写入 {policy_path}\n   targets: {', '.join(pol['targets']) or '(空)'}"
          f"\n   配额 {pol['daily_budget_minutes']} 分钟/天，每次答题放行 "
          f"{pol['unlock_minutes']} 分钟，每日最多 {pol['max_unlocks_per_day']} 次"
          f"\n   下一步：airtv focus status")
    return 0


def _focus_status(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    now = datetime.datetime.now()
    st = focus_mod.roll_day(focus_mod.load_state(state_path), now)
    d = focus_mod.decide(pol, st, now)
    used, budget = int(st.get("used_seconds", 0)), int(pol.get("daily_budget_minutes", 0)) * 60
    inwin = focus_mod.in_window(pol["windows"], now)
    print(f"阶段      : {'已限制' if st.get('phase') == focus_mod.PHASE_LOCKED else '放行'}"
          f"\n当前判定  : {'可看' if d.allowed else '限制'}（{d.reason}）"
          f"\n说明      : {d.detail}"
          f"\n时段内    : {'是' if inwin else '否'}"
          f"\n今日用量  : {used // 60} 分 / {budget // 60} 分，剩余 {max(0, budget - used) // 60} 分"
          f"\n解锁次数  : {int(st.get('unlocks_today', 0))} / {int(pol.get('max_unlocks_per_day', 3))}")
    if st.get("unlock_until"):
        print(f"放行到期  : {st['unlock_until']}")
    if not inwin:
        print(f"下次时段  : {focus_mod.next_window_start(pol['windows'], now) or '未知'}")
    return 0


def _focus_lock(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    if not args.yes:
        print("将禁用这些应用：\n" + "\n".join("   " + p for p in pol["targets"])
              + "\n\n加 --yes 执行（可随时 airtv focus reset 恢复）")
        return 0
    res = focus_mod.lock(_adb(args), pol, state_path=state_path)
    focus_mod.mark_locked(focus_mod.load_state(state_path), state_path, "manual")
    print(f"\n已禁用 {len(res['locked'])} 个，跳过 {len(res['skipped'])} 个，"
          f"失败 {len(res['failed'])} 个")
    return 0 if res["ok"] else 3


def _focus_unlock(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    bank_path = _focus_bank(pol, args.bank or "")
    if not os.path.exists(bank_path):
        print(f"❌ 题库不存在：{bank_path}（先跑 focus bank 检查，或改策略里的 quiz.bank）")
        return 2
    try:
        bank = focus_mod.load_bank(bank_path)
    except ValueError as e:
        print(f"❌ 题库读不了：{e}")
        return 2
    cfg = pol.get("quiz") or {}
    ratio = float(cfg.get("pass_ratio", 0.6))
    qs = focus_mod.pick_questions(bank, int((pol.get("child") or {}).get("grade", 3)),
                                  int(cfg.get("questions", 3)))
    print(f"答对 {len(qs)} 题里的 {max(1, int(round(len(qs) * ratio)))} 题，"
          f"可放行 {pol['unlock_minutes']} 分钟。")
    answers = []
    for i, q in enumerate(qs):
        opts = q.get("options") or []
        print(f"\n第 {i + 1} 题：{q.get('q')}")
        for j, o in enumerate(opts):
            print(f"   {j + 1}) {o}")
        try:
            raw = input(f"答案 1-{len(opts)}（回车跳过）: ").strip()
        except EOFError:
            raw = ""
        answers.append(int(raw) - 1 if raw.isdigit() and 1 <= int(raw) <= len(opts) else -1)
    passed, correct, details = focus_mod.grade_answers(qs, answers, ratio)
    print(f"\n结果：答对 {correct} / {len(qs)}")
    for d in details:
        if not d["ok"]:
            print(f"   ✗ {d['q']} → 正确答案：{d['answer'] + 1}")
            if d.get("explain"):
                print(f"     {d['explain']}")
    if not passed:
        print("\n未通过，不放行。再来一次：airtv focus unlock")
        return 3
    res = focus_mod.unlock(_adb(args), pol, args.minutes or pol["unlock_minutes"],
                           focus_mod.load_state(state_path), state_path)
    if not res["ok"]:
        print(f"\n⛔ {res.get('error') or '解锁失败'}")
        return 3
    print(f"\n✅ 已放行到 {res['unlock_until'][11:16]}")
    return 0


def _focus_serve(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    focus_web.serve(_adb(args), pol, state_path, port=args.port, bind=args.bind or "")
    return 0


def _focus_watch(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    client, interval, last = _adb(args), max(5, int(args.interval)), ""
    print(f"Focus 守护：每 {interval} 秒检查一次，Ctrl+C 结束")
    try:
        while True:
            now = datetime.datetime.now()
            st = focus_mod.roll_day(focus_mod.load_state(state_path), now)
            d = focus_mod.decide(pol, st, now)
            if d.allowed and d.counting:
                st["used_seconds"] = int(st.get("used_seconds", 0)) + interval
                focus_mod.save_state(st, state_path)
            if not d.allowed and st.get("phase") != focus_mod.PHASE_LOCKED:
                print(f"[{now:%H:%M:%S}] {d.reason} → 上锁")
                focus_mod.lock(client, pol, state_path=state_path)
                focus_mod.mark_locked(focus_mod.load_state(state_path), state_path, d.reason)
            elif d.allowed and st.get("phase") == focus_mod.PHASE_LOCKED:
                st["phase"] = focus_mod.PHASE_UNLOCKED
                focus_mod.save_state(st, state_path)
            if d.reason != last:
                print(f"[{now:%H:%M:%S}] {d.reason}（{d.detail}）")
                last = d.reason
            time.sleep(interval)
    except KeyboardInterrupt:
        st = focus_mod.load_state(state_path)
        print(f"\n已停止。当前阶段：{st.get('phase')}"
              f"（已用 {int(st.get('used_seconds', 0)) // 60} 分）")
    return 0


def _focus_reset(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    if not args.yes:
        print("将恢复这些应用（pm enable）：\n" + "\n".join("   " + p for p in pol["targets"])
              + "\n\n并清零今日状态。加 --yes 执行。")
        return 0
    res = focus_mod.restore_all(_adb(args), pol)
    st = focus_mod.load_state(state_path)
    st.update({"phase": focus_mod.PHASE_UNLOCKED, "used_seconds": 0, "unlocks_today": 0,
               "unlock_until": "", "locked_at": "", "last_reason": "reset"})
    focus_mod.save_state(st, state_path)
    print(f"\n✅ 已恢复 {len(res['enabled'])} 个，失败 {len(res['failed'])} 个")
    return 0 if res["ok"] else 3


def _focus_selftest(args) -> int:
    pol, state_path, _ = _focus_load(args)
    if not pol:
        return 2
    if not args.yes:
        print("会在真机上禁用**一个**目标应用并立即恢复，用来确认这台电视能不能用 focus。"
              "\n其它应用不受影响；中间任何一步异常都会兜底恢复。\n\n加 --yes 执行。")
        return 0
    print("自检中（禁用 → 复读 → 查系统 → 恢复）…")
    res = focus_mod.selftest(_adb(args), pol, target=args.target or "", state_path=state_path)
    print()
    if res["ok"]:
        print("✅ 自检通过：这台电视可以正常使用 focus")
        return 0
    print(f"❌ 自检未通过：{res.get('error')}\n"
          "   先跑 `focus reset --yes` 确认全部恢复，再排查是哪一步不成立")
    return 3


def _focus_bank_cmd(args) -> int:
    pol = None
    p = getattr(args, "policy", None) or POLICY
    if os.path.exists(p):
        try:
            pol = focus_mod.load_policy(p)
        except (OSError, ValueError):
            pol = None
    path = args.bank or (_focus_bank(pol) if pol else "") or paths.focus_bank()
    if not os.path.exists(path):
        print(f"❌ 题库不存在：{path}")
        return 2
    try:
        items = focus_mod.load_bank(path)
    except ValueError as e:
        print(f"❌ {e}")
        return 2
    errs = focus_mod.validate_bank(items)
    print(f"题库：{path}\n题数：{len(items)}")
    if errs:
        print(f"发现 {len(errs)} 个问题：\n" + "\n".join("   - " + e for e in errs[:20]))
        return 3
    g: dict = {}
    for it in items:
        g[it.get("grade")] = g.get(it.get("grade"), 0) + 1
    print("年级分布：" + "，".join(f"{k} 年级 {v} 题" for k, v in sorted(g.items())))
    print("✅ 格式正确")
    return 0


def _focus_password(args) -> int:
    policy_path = getattr(args, "policy", None) or POLICY
    if not os.path.exists(policy_path):
        print(f"❌ 还没有配置：{policy_path}")
        return 2
    pol = focus_mod.load_policy(policy_path)
    pw = args.password
    if not pw:
        pw = _ask_password("新的家长密码")
        if pw is None:
            return 2
    try:
        pol["password_hash"] = focus_mod.hash_password(pw)
    except ValueError as e:
        print(f"❌ {e}")
        return 2
    focus_mod.save_policy(pol, policy_path)
    print("✅ 家长密码已更新")
    return 0


def cmd_focus(args) -> int:
    return {
        "init": _focus_init, "status": _focus_status, "lock": _focus_lock,
        "unlock": _focus_unlock, "serve": _focus_serve, "watch": _focus_watch,
        "reset": _focus_reset, "bank": _focus_bank_cmd, "password": _focus_password,
        "selftest": _focus_selftest,
    }[args.action](args)


def cmd_serve(args) -> int:
    client = _adb(args)
    return console.serve(client, state_dir=STATE_DIR, port=args.port,
                         bind=args.bind, token=args.token)


# ---------------- 解析器 ----------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="airtv", description="Air-TV — Android TV 治理控制台（无 root · 可计划 · 可验证 · 可还原）")
    p.add_argument("--version", action="version", version=f"airtv {__version__}")
    p.add_argument("--serial", help="设备序列号或 IP:端口")
    p.add_argument("--adb", dest="adb_path", help="adb 可执行文件路径")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name: str, help_: str, fn, *specs) -> None:
        sp = sub.add_parser(name, help=help_)
        for flag, kw in specs:
            sp.add_argument(flag, **kw)
        sp.set_defaults(func=fn)

    cmd("discover", "扫描局域网内开放 ADB 的电视", cmd_discover,
        ("--subnet", {"help": "网段前缀，如 192.168.1"}),
        ("--port", {"type": int, "default": 5555}))
    cmd("connect", "连接指定电视", cmd_connect,
        ("host", {}), ("--port", {"type": int, "default": 5555}))
    cmd("probe", "读取设备指纹与广告属性", cmd_probe)
    cmd("scan", "扫描包并按风险分级（只读）", cmd_scan,
        ("--profile", {"help": "机型：letv-f55 / xiaomi-mitv4a / generic-androidtv，或 JSON 路径"}),
        ("--export", {"help": "导出 JSON，可作为新 profile 起点"}),
        ("--show", {"choices": ["green", "yellow"], "help": "只列某一级"}))
    cmd("plan", "生成变更计划（默认 dry-run）", cmd_plan,
        ("--profile", {}), ("--batch", {"type": int, "default": 5, "help": "每批包数"}),
        ("--include-yellow", {"action": "store_true"}), ("--force", {"action": "store_true"}),
        ("--execute", {"action": "store_true", "help": "生成可执行计划"}),
        ("-o", {"dest": "output", "help": "计划保存路径"}),
        ("--output", {"dest": "output", "help": "计划保存路径"}))
    cmd("apply", "执行计划（分批 + 健康门禁 + 失败回滚）", cmd_apply,
        ("--plan", {"required": True}), ("--yes", {"action": "store_true"}),
        ("--no-health", {"action": "store_true"}),
        ("--action", {"choices": ["disable", "uninstall"], "default": "disable"}))
    cmd("verify", "健康检查", cmd_verify,
        ("--profile", {}), ("--json", {"action": "store_true"}),
        ("--report", {"action": "store_true", "help": "导出 Markdown 诊断报告"}))
    cmd("snapshot", "快照", cmd_snapshot,
        ("action", {"choices": ["create", "list"]}),
        ("--profile", {}), ("--mirror", {"action": "store_true", "help": "双写到电视"}))
    cmd("restore", "按快照还原（禁用走 enable，卸载走两步装回）", cmd_restore,
        ("--last", {"action": "store_true"}), ("--snapshot", {"help": "快照路径或 ID"}),
        ("--preview", {"action": "store_true"}), ("--dry-run", {"action": "store_true"}))
    cmd("guard", "检测/处理包被静默装回", cmd_guard,
        ("--explain", {"metavar": "PKG", "help": "归因：是谁装的"}),
        ("--heal", {"action": "store_true"}))
    cmd("dns", "导出网关阻断规则", cmd_dns,
        ("--export", {"default": "adguard",
                      "choices": ["adguard", "hosts", "router", "json"]}))
    cmd("proxy", "本机 HTTP 代理：取证 / 拦截", cmd_proxy,
        ("action", {"choices": ["serve", "apply", "revert"]}),
        ("--mode", {"default": "block", "choices": ["observe", "block"]}),
        ("--port", {"type": int, "default": 8889}),
        ("--host-ip", {"dest": "host_ip"}))
    cmd("doctor", "环境与连接自检", cmd_doctor,
        ("--ensure-adb", {"action": "store_true", "help": "检查并恢复 ADB 常开"}))
    cmd("reskin", "换桌面：安装 + 设 Home + 三层验收", cmd_reskin,
        ("action", {"nargs": "?", "default": "list", "choices": ["list", "install"]}),
        ("--launcher", {}), ("--variant", {"default": ""}), ("--apk", {}),
        ("--dry-run", {"action": "store_true"}),
        ("--reboot-verify", {"action": "store_true", "help": "重启复验 Home 与 ADB"}))
    cmd("sig", "签名指纹：核对/锁定 APK 来源", cmd_sig,
        ("--package", {"required": True}), ("--expect", {}))
    cmd("handover", "收尾：检查遗留，必要时关闭 ADB", cmd_handover,
        ("--close-adb", {"action": "store_true"}),
        ("--keep-network", {"action": "store_true"}), ("--yes", {"action": "store_true"}))
    cmd("serve", "手机控制台：同一 Wi-Fi 下用手机打开", cmd_serve,
        ("--port", {"type": int, "default": 8899, "help": "端口，默认 8899"}),
        ("--bind", {"default": "", "help": "监听地址，默认全部网卡"}),
        ("--token", {"default": "", "help": "自定义访问令牌，默认随机"}))
    cmd("adb-guide", "ADB 开启指南（含入口被隐藏时的 9 种路径）", cmd_adb_guide,
        ("--brand", {}), ("--model", {}))
    cmd("install", "安装任意 APK（非桌面：儿童防沉迷 / 播放器 / 投屏）", cmd_install,
        ("--apk", {"required": True}), ("--no-grant", {"action": "store_true"}))
    cmd("focus", "儿童模式：限时 + 答题解锁（不装 TV 端 App）", cmd_focus,
        ("action", {"nargs": "?", "default": "status",
                    "choices": ["init", "status", "lock", "unlock", "serve", "watch",
                                "reset", "bank", "password", "selftest"]}),
        ("--policy", {}), ("--grade", {"type": int, "default": 3}), ("--name", {}),
        ("--password", {}), ("--force", {"action": "store_true"}),
        ("--no-device", {"action": "store_true"}), ("--yes", {"action": "store_true"}),
        ("--port", {"type": int, "default": 8890}), ("--bind", {"default": ""}),
        ("--interval", {"type": int, "default": 30}), ("--bank", {}),
        ("--target", {}), ("--minutes", {"type": int, "default": 0}))
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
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

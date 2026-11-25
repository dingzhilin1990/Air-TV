"""命令行入口。"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import socket
import sys
from typing import List, Optional

from . import (__version__, adbguide, dns, guard, handover, netblock,
               plan as plan_mod, recon, restore, sigcheck, verify)
from . import install as installer
from .workflows import reskin as reskin_wf
from .adb import Adb, AdbError
from .apply import apply as apply_plan
from .risk import Classifier

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = ".tvops"
DEFAULT_PROFILE = os.path.join(ROOT, "profiles", "generic-androidtv.json")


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
    client = _adb(args)
    profile_path = args.profile or DEFAULT_PROFILE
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
    profile_path = args.profile or DEFAULT_PROFILE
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
    if args.profile and os.path.exists(args.profile):
        launcher = _load_profile(args.profile).get("launcher", "")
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
    profile_path = args.profile or DEFAULT_PROFILE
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


def cmd_install(args) -> int:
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

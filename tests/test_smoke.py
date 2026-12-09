#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""不依赖真实设备的冒烟测试。

运行：python tests/test_smoke.py
覆盖：风险分级、计划分批、DNS 导出、模型序列化。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from airtv import dns, paths
from airtv import plan as plan_mod
from airtv.model import DeviceProfile, PackageEntry, Plan, Step
from airtv.risk import FORBIDDEN, GREEN, RED, YELLOW, Classifier


def entry(name, risk="green", purpose="", reason=""):
    return PackageEntry(name=name, risk=risk, purpose=purpose, reason=reason)


class TestRisk(unittest.TestCase):
    def setUp(self):
        self.c = Classifier({})

    def test_forbidden_hardcoded(self):
        for pkg in ["com.stv.commonservice", "com.stv.appdaemon",
                    "com.stv.systemupgrade", "com.stv.deskplatform",
                    "com.android.systemui", "com.android.settings"]:
            risk, reason, src = self.c.classify(pkg)
            self.assertEqual(risk, FORBIDDEN, f"{pkg} 应为禁卸，实际 {risk}")
            self.assertTrue(reason)

    def test_provider_prefix_forbidden(self):
        risk, _, src = self.c.classify("com.android.providers.downloads")
        self.assertEqual(risk, FORBIDDEN)
        self.assertEqual(src, "forbidden")

    def test_green_ads(self):
        for pkg in ["com.stv.bootadmanager", "com.stv.guider", "com.stv.stvpush",
                    "com.stv.reportService", "com.letv.tvos.appstore"]:
            risk, _, _ = self.c.classify(pkg)
            self.assertEqual(risk, GREEN, f"{pkg} 应为 green")

    def test_yellow_functional(self):
        risk, _, _ = self.c.classify("com.stv.miracast")
        self.assertEqual(risk, YELLOW)

    def test_system_prefix_red(self):
        risk, _, _ = self.c.classify("com.mstar.tv.service")
        self.assertEqual(risk, RED)

    def test_profile_overrides(self):
        c = Classifier({"keep": ["com.vendor.weird"], "danger": ["com.vendor.risky"]})
        self.assertEqual(c.classify("com.vendor.weird")[0], FORBIDDEN)
        self.assertEqual(c.classify("com.vendor.risky")[0], RED)

    def test_allowed_matrix(self):
        self.assertTrue(Classifier.allowed(GREEN))
        self.assertFalse(Classifier.allowed(GREEN, include_yellow=False) is False)
        self.assertFalse(Classifier.allowed(YELLOW))
        self.assertTrue(Classifier.allowed(YELLOW, include_yellow=True))
        self.assertFalse(Classifier.allowed(RED))
        self.assertTrue(Classifier.allowed(RED, force=True))
        self.assertFalse(Classifier.allowed(FORBIDDEN, force=True))
        self.assertFalse(Classifier.allowed(FORBIDDEN, include_yellow=True, force=True))


class TestPlan(unittest.TestCase):
    def test_batches_and_exclusion(self):
        entries = [entry(f"com.demo.app{i}") for i in range(12)]
        entries.append(entry("com.stv.commonservice", risk=FORBIDDEN))
        entries.append(entry("com.demo.yellow", risk=YELLOW))
        p = plan_mod.build(entries, "demo", batch=5)
        self.assertEqual(len(p.steps), 3)          # 12 green / 5 = 3 批
        self.assertEqual(len(p.all_packages()), 12)  # 禁卸与 yellow 被排除
        self.assertNotIn("com.stv.commonservice", p.all_packages())
        self.assertNotIn("com.demo.yellow", p.all_packages())

    def test_include_yellow(self):
        entries = [entry("com.a"), entry("com.b", risk=YELLOW)]
        p = plan_mod.build(entries, "demo", include_yellow=True)
        self.assertIn("com.b", p.all_packages())

    def test_save_load_roundtrip(self):
        p = Plan(profile="x", steps=[Step("uninstall_user0", ["a", "b"], 1)])
        tmp = os.path.join(os.path.dirname(__file__), "_tmp_plan.json")
        p.save(tmp)
        try:
            q = Plan.load(tmp)
            self.assertEqual(q.profile, "x")
            self.assertEqual(q.all_packages(), ["a", "b"])
        finally:
            os.path.exists(tmp) and os.remove(tmp)

    def test_render_contains_marks(self):
        entries = [entry("com.a"), entry("com.stv.commonservice", risk=FORBIDDEN,
                                        reason="会卡开机")]
        p = plan_mod.build(entries, "demo")
        text = plan_mod.render(p, entries)
        self.assertIn("🟢", text)
        self.assertIn("禁卸", text)
        self.assertIn("卡开机", text)


class TestDns(unittest.TestCase):
    def test_adguard(self):
        out = dns.export("adguard")
        self.assertIn("||g3.letv.com^", out)
        self.assertIn("||ota-scloud.cp21.ott.cibntv.net^", out)
        # 业务主接口必须出现在"禁止误拦"注释里，而不是规则里
        self.assertNotIn("\n||api-oeco-itv.cp21.ott.cibntv.net^", out)
        self.assertIn("api-oeco-itv.cp21.ott.cibntv.net", out)

    def test_hosts(self):
        out = dns.export("hosts")
        self.assertIn("0.0.0.0 g3.letv.com", out)

    def test_router_and_json(self):
        self.assertIn("g3.letv.com", dns.export("router"))
        self.assertIn('"block"', dns.export("json"))

    def test_unknown_format(self):
        with self.assertRaises(ValueError):
            dns.export("nope")


class TestModel(unittest.TestCase):
    def test_device_profile_slug(self):
        p = DeviceProfile(brand="Xiaomi", model="MiTV4A")
        self.assertEqual(p.slug(), "xiaomi-mitv4a")

    def test_profile_from_dict_ignores_extra(self):
        p = DeviceProfile.from_dict({"model": "F55", "unknown": 1})
        self.assertEqual(p.model, "F55")


class TestLaunchers(unittest.TestCase):
    def setUp(self):
        from airtv.adapters import launcher as L
        self.L = L
        self.specs = L.all_specs()

    def test_registry_loaded(self):
        self.assertGreaterEqual(len(self.specs), 8)
        keys = {s.key for s in self.specs}
        for k in ["aerial", "halo-tv", "tigris", "tvhome-zh", "weatherglass"]:
            self.assertIn(k, keys)

    def test_tigris_package_and_sdk(self):
        s = self.L.get_spec("tigris")
        self.assertEqual(s.package, "com.leslie.tvhome")
        self.assertEqual(s.min_sdk, 28)
        self.assertIn("guard", s.variants)

    def test_helper_not_launcher(self):
        for k in ["developer-enabler", "z7x-adb"]:
            s = self.L.get_spec(k)
            self.assertEqual(s.type, "helper", f"{k} 应为 helper")

    def test_prereq_rejects_old_sdk(self):
        adp = self.L.GenericLauncher(self.L.get_spec("tigris"))
        checks = adp.check_prereq(sdk=23)
        hard_fail = [c for c in checks if c.hard and not c.passed]
        self.assertTrue(hard_fail, "SDK 23 装 Tigris(28+) 应被拒")

    def test_prereq_missing_url_marks_soft(self):
        adp = self.L.GenericLauncher(self.L.get_spec("aerial"))
        checks = adp.check_prereq(sdk=30)
        url_check = [c for c in checks if c.name == "有可用 APK"][0]
        self.assertFalse(url_check.hard, "缺直链不应是硬失败")

    def test_build_required_is_hard(self):
        adp = self.L.GenericLauncher(self.L.get_spec("tv-detox"))
        checks = adp.check_prereq(sdk=30)
        b = [c for c in checks if c.name == "需自行构建"][0]
        self.assertFalse(b.passed)
        self.assertTrue(b.hard)

    def test_sha256_verify(self):
        import hashlib
        import tempfile
        data = b"airtv-test-payload"
        with tempfile.NamedTemporaryFile(delete=False, suffix=".apk") as f:
            f.write(data)
            p = f.name
        try:
            good = hashlib.sha256(data).hexdigest()
            ok, _ = self.L.GenericLauncher._verify(p, good)
            self.assertTrue(ok)
            bad, msg = self.L.GenericLauncher._verify(p, "0" * 64)
            self.assertFalse(bad)
            self.assertIn("不匹配", msg)
            ok2, _ = self.L.GenericLauncher._verify(p, None)
            self.assertTrue(ok2, "未给 sha256 时应放行但告警")
        finally:
            import os
            os.remove(p)


class FakeAdb:
    """只回答 shell 的假设备，用于离线测试纯逻辑路径。"""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def shell(self, cmd, timeout=30):
        self.calls.append(cmd)
        for key, value in self.answers.items():
            if key in cmd:
                return value
        return ""


class TestDisableSemantics(unittest.TestCase):
    """默认动作必须是 disable：可 pm enable 秒回滚，不产生 /data/app 副本。"""

    def test_parse_ok(self):
        from airtv.apply import parse_disable_result
        self.assertEqual(
            parse_disable_result("Package com.stv.bootadmanager new state: disabled-user"),
            "ok")

    def test_parse_skip(self):
        from airtv.apply import parse_disable_result
        self.assertEqual(parse_disable_result("Failure [not installed for 0]"), "skip")
        self.assertEqual(parse_disable_result("Unknown package: com.x"), "skip")

    def test_parse_fail(self):
        from airtv.apply import parse_disable_result
        self.assertEqual(
            parse_disable_result("Error: java.lang.SecurityException: Cannot disable"), "fail")

    def test_default_action_is_disable(self):
        import inspect

        from airtv.apply import apply as apply_fn
        self.assertEqual(inspect.signature(apply_fn).parameters["action"].default, "disable")

    def test_apply_refuses_forbidden_even_if_plan_is_corrupt(self):
        """纵深防御：计划文件被改坏也不能碰硬禁包。"""
        from airtv import apply as apply_mod
        plan = Plan(profile="t", dry_run=False,
                    steps=[Step("disable_user0", ["com.android.systemui"], 1, False)])
        exe = FakeAdb({})
        res = apply_mod.apply(exe, plan, yes=True, health_check=False, out_dir="/tmp/airtv-t")
        self.assertIn("com.android.systemui", res.batches[0].failed)
        self.assertEqual(exe.calls, [], "硬禁包不应产生任何 pm 调用")


class TestSignaturePin(unittest.TestCase):
    def test_parse_fingerprint(self):
        from airtv import sigcheck
        text = "    signatures=PackageSignatures{91bd6a5 [A1B2C3D4]}\n"
        self.assertEqual(sigcheck.parse_fingerprint(text), "a1b2c3d4")

    def test_parse_fingerprint_absent(self):
        from airtv import sigcheck
        self.assertEqual(sigcheck.parse_fingerprint("no such field"), "")

    def test_verdict_matrix(self):
        from airtv import sigcheck
        self.assertEqual(sigcheck.verdict(None, "", "")[0], "unknown")
        self.assertEqual(sigcheck.verdict(None, "", "aa")[0], "new")
        self.assertEqual(sigcheck.verdict("aa", "", "aa")[0], "ok")
        self.assertEqual(sigcheck.verdict("aa", "", "bb")[0], "changed")
        self.assertEqual(sigcheck.verdict("aa", "bb", "bb")[0], "ok", "--expect 优先于本地记录")

    def test_record_then_verify(self):
        import tempfile

        from airtv import sigcheck
        adb = FakeAdb({"dumpsys package com.app.orchard.tv":
                       "signatures=PackageSignatures{aaa [DEADBEEF]}"})
        with tempfile.TemporaryDirectory() as d:
            first = sigcheck.verify_or_record(adb, "com.app.orchard.tv", d)
            self.assertEqual(first["status"], "new")
            second = sigcheck.verify_or_record(adb, "com.app.orchard.tv", d)
            self.assertEqual(second["status"], "ok")

    def test_detects_upstream_resign(self):
        """上游换密钥后重新签名 —— sha256 变了也看不出来，指纹能。"""
        import tempfile

        from airtv import sigcheck
        with tempfile.TemporaryDirectory() as d:
            sigcheck.verify_or_record(
                FakeAdb({"dumpsys": "signatures=PackageSignatures{a [1111]"}), "p", d)
            r = sigcheck.verify_or_record(
                FakeAdb({"dumpsys": "signatures=PackageSignatures{b [2222]"}), "p", d)
            self.assertEqual(r["status"], "changed")
            self.assertIn("签名指纹变了", r["message"])


class TestHandoverGuard(unittest.TestCase):
    def test_proxy_residue_is_hard_fail(self):
        from airtv import handover
        adb = FakeAdb({"http_proxy": "192.0.2.10:8889"})
        checks = handover.residue(adb)
        proxy = [c for c in checks if "代理" in c.name][0]
        self.assertFalse(proxy.passed)
        self.assertTrue(proxy.hard)

    def test_clean_proxy_passes(self):
        from airtv import handover
        adb = FakeAdb({"http_proxy": ":0", "persist.adb.tcp.port": "",
                       "settings get global adb_enabled": "1"})
        checks = handover.residue(adb)
        self.assertTrue([c for c in checks if "代理" in c.name][0].passed)

    def test_refuse_close_when_residue(self):
        from airtv import handover
        adb = FakeAdb({"http_proxy": "192.0.2.10:8889"})
        r = handover.close_adb(adb, yes=True, logger=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertIn("代理", str(r["error"]))
        self.assertNotIn("settings put global adb_enabled 0", adb.calls,
                         "有遗留时不允许真的去关 ADB")

    def test_dry_run_touches_nothing(self):
        from airtv import handover
        adb = FakeAdb({"http_proxy": "", "settings get global adb_enabled": "1"})
        r = handover.close_adb(adb, yes=False, logger=lambda *_: None)
        self.assertTrue(r["ok"])
        self.assertTrue(r["dry_run"])
        self.assertFalse(any("put" in c for c in adb.calls))


class TestCleanYourTVRules(unittest.TestCase):
    """吸收自 CleanYourTV 的硬禁清单与板卡规则。"""

    def setUp(self):
        self.c = Classifier({})

    def test_permission_controller_forbidden(self):
        for pkg in ["com.google.android.permissioncontroller",
                    "com.android.permissioncontroller",
                    "android.ext.services", "android.ext.shared"]:
            self.assertEqual(self.c.classify(pkg)[0], FORBIDDEN, pkg)

    def test_factory_packages_forbidden(self):
        for pkg in ["com.cvte.tv.hkcfac", "mediatek.factorymenu.ui"]:
            self.assertEqual(self.c.classify(pkg)[0], FORBIDDEN, pkg)

    def test_cvte_stock_launcher_forbidden(self):
        self.assertEqual(self.c.classify("com.cvte.tv.launcher.home")[0], FORBIDDEN)

    def test_overlay_modules_forbidden(self):
        self.assertEqual(
            self.c.classify("com.google.android.overlay.modules.permissioncontroller")[0],
            FORBIDDEN)

    def test_firmware_update_is_red(self):
        self.assertEqual(self.c.classify("com.vendor.firmwareupdate")[0], RED)


class TestInstallHelper(unittest.TestCase):
    """通用 APK 安装：失败码要能翻译成可执行建议。"""

    def test_older_sdk_points_to_legacy(self):
        from airtv.install import explain_failure
        msg = explain_failure("Failure [INSTALL_FAILED_OLDER_SDK]")
        self.assertIn("legacy", msg)

    def test_verification_failure_gives_setting(self):
        from airtv.install import explain_failure
        msg = explain_failure("Failure [INSTALL_FAILED_VERIFICATION_FAILURE]")
        self.assertIn("verifier_verify_adb_installs", msg)

    def test_update_incompatible_warns_not_to_uninstall(self):
        from airtv.install import explain_failure
        msg = explain_failure("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]")
        self.assertIn("不要直接卸载", msg)

    def test_unknown_passthrough(self):
        from airtv.install import explain_failure
        self.assertIn("boom", explain_failure("boom"))

    def test_missing_apk_refused(self):
        from airtv import install as installer
        r = installer.install_apk(FakeAdb({}), "definitely-not-here.apk",
                                  logger=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertIn("不存在", r["message"])

    def test_non_apk_refused(self):
        import tempfile

        from airtv import install as installer
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
            p = f.name
        try:
            r = installer.install_apk(FakeAdb({}), p, logger=lambda *_: None)
            self.assertFalse(r["ok"])
            self.assertIn(".apk", r["message"])
        finally:
            os.remove(p)


class TestFocusTime(unittest.TestCase):
    def test_parse_hhmm(self):
        from airtv import focus as F
        self.assertEqual(F.parse_hhmm("16:00"), 960)
        self.assertEqual(F.parse_hhmm("9:05"), 545)
        with self.assertRaises(ValueError):
            F.parse_hhmm("25:00")
        with self.assertRaises(ValueError):
            F.parse_hhmm("abc")

    def test_in_window_weekday(self):
        import datetime

        from airtv import focus as F
        win = [{"days": ["thu"], "start": "16:00", "end": "22:00"}]
        self.assertTrue(F.in_window(win, datetime.datetime(2026, 11, 26, 18, 0)))   # 周四
        self.assertFalse(F.in_window(win, datetime.datetime(2026, 11, 26, 15, 0)))
        self.assertFalse(F.in_window(win, datetime.datetime(2026, 11, 27, 18, 0)))  # 周五

    def test_in_window_cross_midnight(self):
        import datetime

        from airtv import focus as F
        win = [{"days": ["thu", "fri"], "start": "22:00", "end": "01:00"}]
        self.assertTrue(F.in_window(win, datetime.datetime(2026, 11, 26, 23, 30)))
        self.assertTrue(F.in_window(win, datetime.datetime(2026, 11, 27, 0, 30)))

    def test_next_window_start_is_future(self):
        import datetime

        from airtv import focus as F
        win = [{"days": ["fri"], "start": "16:00", "end": "22:00"}]
        s = F.next_window_start(win, datetime.datetime(2026, 11, 26, 20, 0))
        self.assertTrue(s.startswith("11-27"))


def _focus_policy(**kw):
    from airtv import focus as F
    p = F.default_policy()
    p["targets"] = ["com.demo.video"]
    p["windows"] = [{"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                     "start": "16:00", "end": "22:00"}]
    p.update(kw)
    return p


class TestFocusDecision(unittest.TestCase):
    def test_unlock_until_wins_and_does_not_count(self):
        import datetime

        from airtv import focus as F
        now = datetime.datetime(2026, 11, 26, 18, 0)
        st = {"day": F.today_str(now), "used_seconds": 999999,
              "unlock_until": (now + datetime.timedelta(minutes=10)).isoformat()}
        d = F.decide(_focus_policy(), st, now)
        self.assertTrue(d.allowed)
        self.assertFalse(d.counting, "答题换来的时间不该再扣配额")

    def test_budget_exhausted_blocks(self):
        import datetime

        from airtv import focus as F
        now = datetime.datetime(2026, 11, 26, 18, 0)
        st = {"day": F.today_str(now), "used_seconds": 60 * 60, "unlocks_today": 0}
        d = F.decide(_focus_policy(), st, now)
        self.assertFalse(d.allowed)
        self.assertIn("额度", d.reason)

    def test_unlocks_exhausted_blocks(self):
        import datetime

        from airtv import focus as F
        now = datetime.datetime(2026, 11, 26, 18, 0)
        st = {"day": F.today_str(now), "used_seconds": 60 * 60, "unlocks_today": 3}
        d = F.decide(_focus_policy(), st, now)
        self.assertFalse(d.allowed)
        self.assertIn("解锁次数", d.reason)

    def test_outside_window_allow(self):
        import datetime

        from airtv import focus as F
        now = datetime.datetime(2026, 11, 26, 9, 0)
        st = {"day": F.today_str(now), "used_seconds": 0}
        d = F.decide(_focus_policy(), st, now)
        self.assertTrue(d.allowed)
        self.assertFalse(d.counting, "非时段不限制也不计时")

    def test_outside_window_block(self):
        import datetime

        from airtv import focus as F
        now = datetime.datetime(2026, 11, 26, 9, 0)
        st = {"day": F.today_str(now), "used_seconds": 0}
        d = F.decide(_focus_policy(outside_window="block"), st, now)
        self.assertFalse(d.allowed)

    def test_roll_day_resets(self):
        import datetime

        from airtv import focus as F
        st = F.roll_day({"day": "2026-01-01", "used_seconds": 999,
                         "unlocks_today": 2, "phase": "locked"},
                        datetime.datetime(2026, 11, 26, 10, 0))
        self.assertEqual(st["used_seconds"], 0)
        self.assertEqual(st["unlocks_today"], 0)
        self.assertEqual(st["phase"], F.PHASE_UNLOCKED)


class TestFocusQuiz(unittest.TestCase):
    def test_pick_filters_by_grade(self):
        from airtv import focus as F
        bank = [{"id": "a", "grade": 1}, {"id": "b", "grade": 5}, {"id": "c", "grade": 2}]
        picked = F.pick_questions(bank, grade=2, count=5)
        self.assertEqual({q["id"] for q in picked}, {"a", "c"})

    def test_pick_no_duplicates(self):
        from airtv import focus as F
        bank = [{"id": str(i), "grade": 1} for i in range(10)]
        picked = F.pick_questions(bank, grade=1, count=4)
        self.assertEqual(len({q["id"] for q in picked}), 4)

    def test_grade_pass_and_fail(self):
        from airtv import focus as F
        qs = [{"id": "1", "answer": 0}, {"id": "2", "answer": 1}, {"id": "3", "answer": 2}]
        ok, correct, _ = F.grade_answers(qs, [0, 1, -1], 0.6)
        self.assertTrue(ok)
        self.assertEqual(correct, 2)
        ok2, correct2, _ = F.grade_answers(qs, [0, -1, -1], 0.6)
        self.assertFalse(ok2)
        self.assertEqual(correct2, 1)


class TestFocusPolicyAndPassword(unittest.TestCase):
    def test_valid_policy(self):
        from airtv import focus as F
        self.assertEqual(F.validate_policy(_focus_policy()), [])

    def test_reject_forbidden_target(self):
        from airtv import focus as F
        p = _focus_policy()
        p["targets"] = ["com.android.systemui"]
        errs = " ".join(F.validate_policy(p))
        self.assertIn("硬禁包", errs)

    def test_reject_overlap(self):
        from airtv import focus as F
        p = _focus_policy()
        p["always_allow"] = ["com.demo.video"]
        errs = " ".join(F.validate_policy(p))
        self.assertIn("同时在", errs)

    def test_reject_bad_window(self):
        from airtv import focus as F
        p = _focus_policy()
        p["windows"] = [{"days": ["funday"], "start": "9:00", "end": "25:00"}]
        errs = " ".join(F.validate_policy(p))
        self.assertIn("HH:MM", errs)
        self.assertIn("非法星期", errs)

    def test_password_roundtrip(self):
        from airtv import focus as F
        h = F.hash_password("2468", iterations=1000)
        self.assertTrue(F.verify_password("2468", h))
        self.assertFalse(F.verify_password("1357", h))
        self.assertFalse(F.verify_password("2468", "garbage"))

    def test_short_password_rejected(self):
        from airtv import focus as F
        with self.assertRaises(ValueError):
            F.hash_password("12")


class TestFocusBankAndScope(unittest.TestCase):
    def test_sample_bank_is_valid(self):
        from airtv import focus as F
        path = paths.focus_bank()
        items = F.load_bank(path)
        self.assertGreaterEqual(len(items), 20)
        self.assertEqual(F.validate_bank(items), [])

    def test_bank_detects_bad_answer_index(self):
        from airtv import focus as F
        items = [{"_line": 1, "id": "x", "grade": 3, "subject": "math",
                  "q": "1+1", "options": ["1", "2"], "answer": 5}]
        self.assertTrue(any("answer" in e for e in F.validate_bank(items)))

    def test_refuse_always_allow_and_launcher(self):
        from airtv import focus as F
        p = _focus_policy()
        self.assertTrue(F._refuse("com.demo.video", p) == "")
        self.assertIn("白名单", F._refuse("com.android.settings", p))
        self.assertIn("桌面", F._refuse("com.foo.launcher", p))
        self.assertIn("硬禁包", F._refuse("com.stv.deskplatform", p))


class TestReskinPreflight(unittest.TestCase):
    """厂商 HOME 限制的识别（不连设备）。"""

    def _adb(self, packages):
        return FakeAdb({
            "pm list packages": "".join("package:%s\n" % p for p in packages),
            "resolve-activity": "com.example.launcher/.Home",
            "dumpsys wifi": "",
            "dumpsys activity activities": "",
        })

    def test_detects_vendor_home_risk(self):
        from airtv.workflows import reskin
        pf = reskin.preflight(self._adb([
            "com.coocaa.tv", "com.tcl.tv", "com.mitv.tvhome", "com.android.systemui"]))
        self.assertEqual(pf["vendor_home_risky"], ["创维/酷开", "TCL", "小米"])

    def test_no_vendor_risk_on_plain_android(self):
        from airtv.workflows import reskin
        pf = reskin.preflight(self._adb(["com.android.systemui", "org.example.app"]))
        self.assertEqual(pf["vendor_home_risky"], [])


class TestFocusWeb(unittest.TestCase):
    """答题页的路由与 token 保护（真起一个 HTTP 服务，不需要电视）。"""

    def test_requires_token_and_serves_quiz(self):
        import tempfile
        import threading
        import urllib.error
        import urllib.request

        from airtv import focus_web

        pol = _focus_policy()
        pol["quiz"]["bank"] = paths.focus_bank()
        with tempfile.TemporaryDirectory() as d:
            httpd, tok, _ = focus_web.build_server(
                FakeAdb({}), pol, os.path.join(d, "focus-state.json"),
                port=0, bind="127.0.0.1", token="t0k")
            port = httpd.server_address[1]
            th = threading.Thread(target=httpd.serve_forever, daemon=True)
            th.start()
            try:
                base = "http://127.0.0.1:%d" % port
                with urllib.request.urlopen(base + "/?t=t0k", timeout=5) as r:
                    self.assertIn("开始答题", r.read().decode())

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(base + "/", timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                req = urllib.request.Request(base + "/start?t=t0k", data=b"", method="POST")
                with urllib.request.urlopen(req, timeout=5) as r:
                    quiz = r.read().decode()
                self.assertIn("第 1 / 3 题", quiz)
            finally:
                httpd.shutdown()
                httpd.server_close()


class FakeFocusAdb:
    """只实现 focus 用到的四条命令，用来验证禁用/启用路径。"""

    def __init__(self, installed, disabled=None):
        self.installed = list(installed)
        self.disabled = set(disabled or [])
        self.calls = []

    def shell(self, cmd, timeout=30):
        import re as _re
        self.calls.append(cmd)
        if "pm list packages -d" in cmd:
            return "".join("package:%s\n" % p for p in sorted(self.disabled))
        if cmd.strip() == "pm list packages":
            return "".join("package:%s\n" % p for p in sorted(self.installed))
        if "sys.boot_completed" in cmd:
            return "1\n"
        if "mCurrentFocus" in cmd:
            return "  mCurrentFocus=Window{1 u0 com.demo.launcher/com.demo.launcher.Home}"
        m = _re.match(r"pm disable-user --user 0 (\S+)", cmd)
        if m:
            self.disabled.add(m.group(1))
            return "Package %s new state: disabled-user" % m.group(1)
        m = _re.match(r"pm enable (\S+)", cmd)
        if m:
            self.disabled.discard(m.group(1))
            return "Package %s new state: enabled" % m.group(1)
        return ""


class TestFocusEntertainment(unittest.TestCase):
    """禁用/启用是唯一可能把电视搞得难用的动作，必须逐条钉住。"""

    def _adb(self):
        return FakeFocusAdb(["com.demo.video", "com.android.permissioncontroller",
                             "com.demo.game"])

    def test_lock_only_touches_targets_and_skips_dangerous(self):
        import tempfile

        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video", "com.android.permissioncontroller",
                          "com.demo.notinstalled", "com.demo.game"]
        with tempfile.TemporaryDirectory() as d:
            adb = self._adb()
            res = F.lock(adb, pol, logger=lambda *_: None,
                         state_path=os.path.join(d, "s.json"))
            self.assertEqual(sorted(res["locked"]), ["com.demo.game", "com.demo.video"])
            self.assertEqual(adb.disabled, {"com.demo.video", "com.demo.game"})
            self.assertFalse(any("disable-user" in c and "permissioncontroller" in c
                                 for c in adb.calls),
                             "硬禁包不能下发任何禁用命令")
            reasons = " ".join(r for _, r in res["skipped"])
            self.assertIn("硬禁包", reasons)
            self.assertIn("未安装", reasons)

    def test_unlock_enables_and_counts_once(self):
        import tempfile

        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video"]
        with tempfile.TemporaryDirectory() as d:
            state_path = os.path.join(d, "s.json")
            adb = FakeFocusAdb(["com.demo.video"], disabled={"com.demo.video"})
            st = {"day": F.today_str(), "used_seconds": 0, "unlocks_today": 0}
            res = F.unlock(adb, pol, 20, st, state_path, logger=lambda *_: None)
            self.assertTrue(res["ok"])
            self.assertEqual(adb.disabled, set())
            saved = F.load_state(state_path)
            self.assertEqual(saved["unlocks_today"], 1)
            self.assertTrue(saved["unlock_until"])

    def test_unlock_respects_daily_limit(self):
        import tempfile

        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video"]
        pol["max_unlocks_per_day"] = 2
        with tempfile.TemporaryDirectory() as d:
            adb = FakeFocusAdb(["com.demo.video"], disabled={"com.demo.video"})
            st = {"day": F.today_str(), "used_seconds": 0, "unlocks_today": 2}
            res = F.unlock(adb, pol, 20, st, os.path.join(d, "s.json"),
                           logger=lambda *_: None)
            self.assertFalse(res["ok"])
            self.assertIn("次数", str(res.get("error")))
            self.assertEqual(adb.disabled, {"com.demo.video"}, "超限时不能放行")

    def test_selftest_passes_and_restores(self):
        import tempfile

        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video"]
        with tempfile.TemporaryDirectory() as d:
            adb = FakeFocusAdb(["com.demo.video"])
            res = F.selftest(adb, pol, logger=lambda *_: None,
                             state_path=os.path.join(d, "s.json"))
            self.assertTrue(res["ok"], res)
            self.assertEqual(adb.disabled, set(), "自检结束必须恢复")

    def test_selftest_refuses_forbidden_target(self):
        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video"]
        res = F.selftest(FakeFocusAdb(["com.demo.video"]), pol,
                         target="com.android.permissioncontroller",
                         logger=lambda *_: None)
        self.assertFalse(res["ok"])
        self.assertIn("不能作为测试目标", res["error"])

    def test_selftest_refuses_when_already_disabled(self):
        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video"]
        adb = FakeFocusAdb(["com.demo.video"], disabled={"com.demo.video"})
        res = F.selftest(adb, pol, logger=lambda *_: None)
        self.assertFalse(res["ok"])
        self.assertIn("已被禁用", res["error"])

    def test_restore_all_enables_everything_disabled(self):
        from airtv import focus as F
        pol = _focus_policy()
        pol["targets"] = ["com.demo.video", "com.demo.game"]
        adb = FakeFocusAdb(["com.demo.video", "com.demo.game"],
                           disabled={"com.demo.video", "com.demo.game"})
        res = F.restore_all(adb, pol, logger=lambda *_: None)
        self.assertTrue(res["ok"])
        self.assertEqual(adb.disabled, set())


class TestOutputEncoding(unittest.TestCase):
    """Windows 重定向到 NUL 时 isatty() 为 True，0.2.1 因此没生效。
    现在按"能不能编码探针"判断，这里钉住该行为。"""

    def test_only_switch_streams_that_cannot_encode(self):
        import sys

        import airtv

        class Fake:
            def __init__(self, enc):
                self.encoding = enc
                self.calls = []

            def reconfigure(self, **kw):
                self.calls.append(kw)

        bad, good = Fake("cp1252"), Fake("utf-8")
        old = (sys.stdout, sys.stderr)
        sys.stdout, sys.stderr = bad, good
        try:
            airtv._force_utf8()
        finally:
            sys.stdout, sys.stderr = old
        self.assertEqual(bad.calls[0]["encoding"], "utf-8")
        self.assertEqual(bad.calls[0]["errors"], "replace")
        self.assertEqual(good.calls, [], "UTF-8 流不该被动")


class TestAdbDevices(unittest.TestCase):
    """设备状态解析与"连不上"的解释（借鉴 XMF 的设备层做法）。"""

    SAMPLE = """* daemon not running; starting now at tcp:5037
* daemon started successfully
List of devices attached
192.168.1.20:5555      device product:le max model:LeTV_F55 device:le max
192.168.1.21:5555      unauthorized
192.168.1.22:5555      offline
emulator-5554          no permissions (user in plugdev group)
"""

    def test_parse_keeps_raw_state(self):
        from airtv.adb import parse_devices
        ds = parse_devices(self.SAMPLE)
        self.assertEqual([d.state for d in ds],
                         ["device", "unauthorized", "offline", "no permissions"])
        self.assertEqual(ds[0].model, "LeTV_F55")
        self.assertTrue(ds[0].online)
        self.assertFalse(ds[1].online)

    def test_advice_is_actionable(self):
        from airtv.adb import describe_state, parse_devices
        ds = parse_devices(self.SAMPLE)
        self.assertIn("允许", describe_state(ds[1]))
        self.assertIn("kill-server", describe_state(ds[2]))

    def _fake(self, text, serial=None):
        from airtv.adb import Adb, AdbError

        class Fake(Adb):
            def __init__(self):
                super().__init__(adb_path="adb", serial=serial)
                self.text = text

            def _text(self, args, timeout=None):
                return self.text

            def connect(self, host, port=5555, timeout=12):
                raise AdbError("连不上")

        return Fake()

    def test_single_online_is_picked(self):
        a = self._fake(self.SAMPLE)
        self.assertTrue(a.ensure())
        self.assertEqual(a.serial, "192.168.1.20:5555")

    def test_multiple_online_requires_serial(self):
        from airtv.adb import AdbError
        text = ("List of devices attached\n"
                "192.168.1.20:5555 device\n192.168.1.21:5555 device\n")
        with self.assertRaises(AdbError) as ctx:
            self._fake(text).ensure()
        self.assertIn("多台", str(ctx.exception))

    def test_unauthorized_target_explains(self):
        from airtv.adb import AdbError
        with self.assertRaises(AdbError) as ctx:
            self._fake(self.SAMPLE, serial="192.168.1.21:5555").ensure()
        self.assertIn("允许", str(ctx.exception))

    def test_none_online_gives_steps(self):
        from airtv.adb import AdbError
        text = "List of devices attached\n192.168.1.22:5555 offline\n"
        with self.assertRaises(AdbError) as ctx:
            self._fake(text).ensure()
        self.assertIn("airtv doctor", str(ctx.exception))


class TestAdbApiUsage(unittest.TestCase):
    """静态护栏：凡是 adb.xxx() 调用，xxx 必须是 Adb 上真实存在的方法。

    0.3.0 的 reskin 调了不存在的 ensure_connected()，外面套着
    `except Exception: continue`，于是 --reboot-verify 从上线起就没成功过，
    也不报错。这个测试把这类拼写/改名错误挡在 CI。
    """

    def test_every_adb_call_exists(self):
        import ast
        import glob

        from airtv.adb import Adb

        missing = []
        for path in glob.glob("airtv/**/*.py", recursive=True):
            tree = ast.parse(open(path, encoding="utf-8").read(), path)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                if (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                        and fn.value.id == "adb" and not hasattr(Adb, fn.attr)):
                    missing.append(f"{path}:{node.lineno} adb.{fn.attr}()")
        self.assertEqual(missing, [], "调用了 Adb 上不存在的方法：" + "; ".join(missing))


class FakeRebootAdb:
    """可控的假设备：能模拟"重启成功""根本没重启""设备不回来"。"""

    serial = "fake"

    def __init__(self, comes_back=True, booted=True, uptimes=("100.0 1.0", "10.0 1.0")):
        self.comes_back = comes_back
        self.booted = booted
        self.uptimes = list(uptimes)
        self.calls = []

    def shell(self, cmd, timeout=None, retry=True):
        self.calls.append(cmd)
        if cmd == "reboot":
            return ""
        if "boot_completed" in cmd:
            return "1" if self.booted else "0"
        if "uptime" in cmd:
            return self.uptimes.pop(0) if self.uptimes else (self.uptimes and "0.0" or "0.0")
        return ""

    def wait_for_device(self, timeout=120):
        self.calls.append("wait-for-device")
        return self.comes_back


class TestReskinRebootVerify(unittest.TestCase):
    """0.3.1 修复：reboot_and_verify 曾调用不存在的 adb.ensure_connected()。"""

    def _run(self, adb, timeout=3):
        from airtv.workflows import reskin
        return reskin.reboot_and_verify(adb, "com.demo.launcher", timeout=timeout,
                                        logger=lambda *_: None)

    def test_success_uses_wait_for_device(self):
        adb = FakeRebootAdb()
        checks = self._run(adb)
        self.assertTrue(checks[0].passed, checks[0].detail)
        self.assertEqual(adb.calls[0], "cat /proc/uptime", "先取基线开机时长")
        self.assertIn("reboot", adb.calls)
        self.assertLess(adb.calls.index("reboot"), adb.calls.index("wait-for-device"))

    def test_device_never_returns_fails_without_hanging(self):
        adb = FakeRebootAdb(comes_back=False)
        checks = self._run(adb, timeout=3)
        self.assertFalse(checks[0].passed)
        self.assertIn("超时", checks[0].detail)

    def test_uptime_not_reset_is_not_success(self):
        """adb 返回 boot_completed=1 但开机时长没重置 = 根本没重启成功。"""
        adb = FakeRebootAdb(uptimes=("100.0 1.0", "99.0 1.0"))
        checks = self._run(adb)
        self.assertFalse(checks[0].passed, "开机时长没重置，不能算重启成功")


class TestScreencapNoise(unittest.TestCase):
    """小米电视 Android 6 会在 PNG 前打 "argc: 2"，只认首 4 字节会误判黑屏。"""

    def _fake(self, payload, code=0):
        from airtv.adb import Adb

        class Fake(Adb):
            def _exec(self, args, timeout=None, binary=False):
                return code, payload

        return Fake(adb_path="adb", serial="x")

    def test_strips_leading_noise(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 30000
        got = self._fake(b"argc: 2 \n" + png).screencap()
        self.assertTrue(got.startswith(b"\x89PNG"))
        self.assertEqual(len(got), len(png))

    def test_no_png_returns_none(self):
        self.assertIsNone(self._fake(b"error: no display").screencap())

    def test_failed_exit_returns_none(self):
        self.assertIsNone(self._fake(b"\x89PNG...", code=1).screencap())


class TestDisableBlockedFirmware(unittest.TestCase):
    """MIUI 电视禁止 adb 改组件状态，报错要能指向原因而不是让人反复重试。"""

    def test_security_exception_message(self):
        from airtv.apply import _disable_user0

        class Fake:
            def shell(self, cmd, timeout=None, retry=True):
                return ("Error: java.lang.SecurityException: Permission Denial: "
                        "attempt to change component state from pid=1, uid=2000")

        status, msg = _disable_user0(Fake(), "com.demo.app")
        self.assertEqual(status, "fail")
        self.assertIn("禁止", msg)
        self.assertIn("install-existing", msg, "要提示 uninstall 在 Android 6 不可回滚")


class TestHomeCapable(unittest.TestCase):
    """Android 6 的 MIUI 电视没有 cmd 命令，reskin 装完也切不过去——
    必须提前拒绝，而不是装完才发现。"""

    def test_detects_missing_cmd(self):
        from airtv.workflows import reskin

        class Fake:
            def shell(self, cmd, timeout=None, retry=True):
                return "/system/bin/sh: cmd: not found"

        self.assertFalse(reskin.home_capable(Fake()))

    def test_reskin_aborts_before_touching_device(self):
        from airtv.workflows import reskin

        class Fake:
            serial = "x"
            def shell(self, cmd, timeout=None, retry=True):
                if "cmd " in cmd:
                    return "/system/bin/sh: cmd: not found"
                raise AssertionError("不该走到这一步：" + cmd)

        res = reskin.run(Fake(), "aerial", logger=lambda *_: None)
        self.assertFalse(res["ok"])
        self.assertIn("cmd", res["error"])
        self.assertEqual(res["steps"], [], "中止前不应有任何步骤")

    def test_gate_blocks_non_guard_and_points_to_guard(self):
        from airtv.workflows import reskin

        class NoCmd:
            def shell(self, cmd, timeout=None, retry=True):
                return "/system/bin/sh: cmd: not found"

        err = reskin.home_gate_error(NoCmd(), "standard")
        self.assertIn("Guard", err, "必须给出 Guard 这条出路")
        self.assertIn("--variant guard", err)

    def test_gate_allows_guard_variant(self):
        from airtv.workflows import reskin

        class NoCmd:
            def shell(self, cmd, timeout=None, retry=True):
                return "/system/bin/sh: cmd: not found"

        self.assertEqual(reskin.home_gate_error(NoCmd(), "guard"), "")

    def test_cmd_available_passes(self):
        from airtv.workflows import reskin

        class Fake:
            def shell(self, cmd, timeout=None, retry=True):
                return "com.mitv.tvhome/com.mitv.tvhome.MainActivityUserMode"

        self.assertTrue(reskin.home_capable(Fake()))


class TestGuardPermission(unittest.TestCase):
    """Guard 变体不声明 HOME，靠无障碍接管；授权能自动写就不该让用户去菜单里翻。"""

    DUMPSYS = """Packages:
  Package [app.orchard.tv] (abc):
    Service Resolver Table:
      app.orchard.tv/.guard.RevivalService filter abc
        Action: "android.accessibilityservice.AccessibilityService"
      app.orchard.tv/.guard.RevivalListener filter def
        Action: "android.service.notification.NotificationListenerService"
"""

    def _fake(self, current="null"):
        outer = self

        class Fake:
            def __init__(self):
                self.writes = []
            def shell(self, cmd, timeout=None, retry=True):
                if cmd.startswith("dumpsys package"):
                    return outer.DUMPSYS
                if cmd.startswith("settings get"):
                    return current
                if cmd.startswith("settings put"):
                    self.writes.append(cmd)
                    return ""
                return ""
        return Fake()

    def test_find_components(self):
        from airtv import guardperm
        comps = guardperm.find_components(self._fake(), "app.orchard.tv")
        self.assertEqual(comps["accessibility"], "app.orchard.tv/.guard.RevivalService")
        self.assertEqual(comps["notification"], "app.orchard.tv/.guard.RevivalListener")

    def test_writes_both_settings(self):
        from airtv import guardperm
        adb = self._fake()
        out = guardperm.enable(adb, "app.orchard.tv", logger=lambda *_: None)
        self.assertEqual(out["accessibility"], "ok")
        joined = " | ".join(adb.writes)
        self.assertIn("enabled_accessibility_services", joined)
        self.assertIn("enabled_notification_listeners", joined)
        self.assertIn("accessibility_enabled 1", joined)

    def test_does_not_duplicate_existing(self):
        from airtv import guardperm
        adb = self._fake(current="app.orchard.tv/.guard.RevivalService")
        out = guardperm.enable(adb, "app.orchard.tv", logger=lambda *_: None)
        self.assertEqual(out["accessibility"], "already")

    def test_missing_variant_reports(self):
        from airtv import guardperm

        class Empty:
            def shell(self, cmd, timeout=None, retry=True):
                return "Package [x]: no services"

        out = guardperm.enable(Empty(), "x", logger=lambda *_: None)
        self.assertEqual(out["accessibility"], "missing")


class SmokeAdb:
    """最小设备替身：只要能回空串，就能暴露"调用了不存在的名字"这类错误。"""

    serial = "fake"

    def __init__(self, **answers):
        self.answers = answers

    def shell(self, cmd, timeout=None, retry=True):
        for k, v in self.answers.items():
            if k in cmd:
                return v
        return ""

    def prop(self, name):
        return self.answers.get(name, "")

    def screencap(self, timeout=40):
        return b"\x89PNG" + b"0" * 30000


class TestModuleSmoke(unittest.TestCase):
    """每个模块的主要入口都用假设备跑一遍。

    起因：重构时给 handover/adbguide/verify 换了 helper，却忘了补 import，
    105 项测试全绿也发现不了——因为没人走到那几行。宁可多这 20 行。
    """

    def test_recon_helpers(self):
        from airtv import recon
        a = SmokeAdb(**{
            "mCurrentFocus": "mCurrentFocus=Window{a u0 com.mitv.tvhome/.Main}",
            "boot_completed": "1", "adb_enabled": "1", "http_proxy": "(none)",
            "ro.product.model": "MiTV4", "ro.build.version.sdk": "23",
            "pm list packages": "package:com.a\npackage:com.b",
        })
        self.assertIn("mCurrentFocus", recon.current_focus(a))
        self.assertTrue(recon.boot_completed(a))
        self.assertEqual(recon.adb_enabled(a), "1")
        self.assertEqual(recon.installed_packages(a), {"com.a", "com.b"})
        self.assertEqual(recon.probe(a).model, "MiTV4")

    def test_handover_residue(self):
        from airtv import handover
        checks = handover.residue(SmokeAdb(**{
            "http_proxy": "(none)", "adb_enabled": "1", "persist.adb.tcp.port": "5555"}))
        self.assertTrue(checks and all(hasattr(c, "name") for c in checks))

    def test_verify_run(self):
        from airtv import verify
        rep = verify.run(SmokeAdb(**{
            "boot_completed": "1", "bootanim": "stopped",
            "mCurrentFocus": "mCurrentFocus=Window{a u0 com.mitv.tvhome}"}), screenshot=True)
        self.assertIsNotNone(rep)
        self.assertTrue(any(c.passed for c in rep.checks))

    def test_apply_and_restore_symbols(self):
        from airtv import apply as ap
        from airtv import plan as pl
        from airtv import restore as rs
        for mod, name in ((ap, "apply"), (rs, "disabled_packages"), (pl, "build")):
            self.assertTrue(hasattr(mod, name), "%s.%s 不见了" % (mod.__name__, name))


class FakeConsoleAdb:
    """手机控制台用的假设备：够 status / verify / snapshot 跑完。"""

    serial = "192.168.1.23:5555"

    def shell(self, cmd, timeout=None, retry=True):
        if "ro.product.model" in cmd:
            return "MiTV4-ANSM0\nXiaomi\n6.0.1\n23\n22.10.20\n"
        if "pm list packages -f" in cmd:
            return ("package:/system/app/a.apk=com.a\n"
                    "package:/data/app/b.apk=com.b\n")
        if "mCurrentFocus" in cmd:
            return "mCurrentFocus=Window{a u0 com.mitv.tvhome/.Main}"
        if "bootanim" in cmd:
            return "stopped"
        if "logcat" in cmd:
            return ""
        return ""

    def prop(self, name):
        return "1" if "boot_completed" in name else ""

    def screencap(self, timeout=40):
        return b"\x89PNG" + b"0" * 30000

    def package_path(self, pkg):
        return "/system/app/a.apk"


class TestConsole(unittest.TestCase):
    """手机控制台：token 必须拦得住，三个动作要能跑。"""

    def setUp(self):
        import tempfile
        import threading

        from airtv import console
        self.tmp = tempfile.mkdtemp(prefix="airtv-console-")
        self.httpd, self.token, self.url = console.build_server(
            FakeConsoleAdb(), state_dir=self.tmp, port=0, bind="127.0.0.1", token="tk")
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def _req(self, path, token="tk", data=None):
        import json
        import urllib.request
        base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        url = base + path + ("&" if "?" in path else "?") + "t=" + token
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body,
                                     headers={"Content-Type": "application/json"})
        return urllib.request.urlopen(req, timeout=5)

    def test_page_requires_token(self):
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._req("/", token="bad")
        self.assertEqual(ctx.exception.code, 403)

    def test_status_payload(self):
        import json
        r = self._req("/api/status")
        data = json.loads(r.read())
        self.assertEqual(data["device"]["model"], "MiTV4-ANSM0")
        self.assertIn("score", data["health"])
        self.assertEqual(sum(data["packages"].values()), 2)

    def test_snapshot_and_restore_guard(self):
        import json
        import os
        r = self._req("/api/snapshot", data={})
        name = json.loads(r.read())["file"]
        self.assertTrue(os.path.exists(os.path.join(self.tmp, name)))
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._req("/api/restore", data={})
        self.assertEqual(ctx.exception.code, 400, "没 confirm 不许恢复")

    def test_qr_endpoint(self):
        r = self._req("/qr.svg")
        body = r.read().decode()
        self.assertIn("<svg", body)
        self.assertIn("svg", r.headers.get("Content-Type", ""))

    def test_qr_needs_token(self):
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._req("/qr.svg", token="bad")
        self.assertEqual(ctx.exception.code, 403)

    def test_verify_action(self):
        import json
        r = self._req("/api/verify", data={})
        data = json.loads(r.read())
        self.assertIsInstance(data["score"], int)
        self.assertTrue(data["checks"])


class TestQR(unittest.TestCase):
    """扫码免 token：二维码本身要能精确还原 URL。"""

    def test_svg_shape(self):
        from airtv import qr
        svg = qr.svg("http://192.168.1.181:8899/?t=abc123")
        self.assertIn("<svg", svg)
        self.assertIn("<path", svg)
        self.assertIn("shape-rendering=\"crispEdges\"", svg)

    def test_ascii_blocks(self):
        from airtv import qr
        art = qr.ascii("http://192.168.1.181:8899/?t=abc123")
        self.assertIn("██", art)
        self.assertGreater(len(art.splitlines()), 20)

    def test_longer_url_grows(self):
        from airtv import qr
        short = qr.svg("http://a/?t=1")
        long = qr.svg("http://192.168.100.200:8899/?t=" + "x" * 60)
        self.assertGreater(len(long), len(short))


class TestPackaging(unittest.TestCase):
    """二维码是内联包，最容易在 pip 安装后丢掉——用配置断言钉住。"""

    def test_vendor_declared_in_pyproject(self):
        import pathlib

        try:
            import tomllib  # 3.11+
        except ModuleNotFoundError:             # 3.10 没有，跳过这条
            self.skipTest("tomllib 需要 Python 3.11+")
        root = pathlib.Path(__file__).resolve().parents[1]
        cfg = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn("airtv.vendor", cfg["tool"]["setuptools"]["packages"])
        self.assertIn("qr", cfg["project"].get("optional-dependencies", {}))

    def test_vendor_module_importable(self):
        from airtv.vendor.qrcodegen import QrCode
        q = QrCode.encode_text("http://x", QrCode.Ecc.LOW)
        self.assertGreater(q.get_size(), 0)

    def test_qr_prefers_installed_then_vendor(self):
        from airtv import qr
        self.assertTrue(qr.QrCode.__module__.endswith(("qrcodegen", "airtv.vendor.qrcodegen")))


class RecAdb:
    """记录调用的假设备，用来验证回滚到底执行了哪几条命令。"""

    serial = "fake"

    def __init__(self, disable="new state: disabled", enable="new state: enabled",
                 uninstall="Success", install="Success", apk="/system/app/x/x.apk"):
        self.disable, self.enable = disable, enable
        self.uninstall, self.install, self.apk = uninstall, install, apk
        self.calls = []

    def shell(self, cmd, timeout=None, retry=True):
        self.calls.append(cmd)
        if "disable-user" in cmd:
            return self.disable
        if cmd.startswith("pm enable"):
            return self.enable
        if "dumpsys package" in cmd:
            return "codePath=/system/app/x"
        if cmd.startswith("ls "):
            return self.apk
        if cmd.startswith("pm install"):
            return self.install
        if "pm uninstall" in cmd:
            return self.uninstall
        return ""

    def ran(self, needle):
        return any(needle in c for c in self.calls)


def _plan(*batches, action="disable"):
    from airtv.model import Plan, Step
    steps = [Step(action=action, packages=list(pkgs), batch=i + 1, gate=True)
             for i, pkgs in enumerate(batches)]
    return Plan(profile="test", steps=steps, dry_run=False)


def _report(ok, score=80):
    from airtv.model import HealthReport
    return HealthReport(ok=ok, score=score, checks=[])


class TestApplyRollback(unittest.TestCase):
    """回滚分支：门禁失败 → 回滚 → 复验；复验仍坏 → 中止；连续失败 → 熔断。"""

    def _run(self, plan, reports, adb=None, action="disable"):
        import tempfile
        from unittest.mock import patch

        import airtv.apply as apply_mod
        adb = adb or RecAdb()
        with patch.object(apply_mod.verify, "run", side_effect=reports):
            res = apply_mod.apply(adb, plan, yes=True, action=action,
                                  logger=lambda *_: None,
                                  out_dir=tempfile.mkdtemp(prefix="airtv-apply-"))
        return res, adb

    def test_gate_fail_rolls_back(self):
        res, adb = self._run(_plan(["com.a"]), [_report(False, 40), _report(True, 90)])
        self.assertTrue(res.batches[0].rolled_back)
        self.assertFalse(res.aborted)
        self.assertTrue(adb.ran("pm enable com.a"), "回滚必须真的把包启用回来")

    def test_rollback_still_bad_aborts(self):
        res, adb = self._run(_plan(["com.a"], ["com.b"]),
                             [_report(False, 40), _report(False, 30)])
        self.assertTrue(res.aborted)
        self.assertIn("回滚后仍不健康", res.abort_reason)
        self.assertEqual(len(res.batches), 1, "中止后不应继续下一批")
        self.assertFalse(adb.ran("com.b"), "第二批不该被执行")

    def test_consecutive_fail_trips_breaker(self):
        res, _ = self._run(_plan(["com.a"], ["com.b"]),
                           [_report(False, 40), _report(True, 90),
                            _report(False, 40), _report(True, 90)])
        self.assertTrue(res.aborted)
        self.assertIn("熔断", res.abort_reason)

    def test_uninstall_rollback_reinstalls(self):
        res, adb = self._run(_plan(["com.a"], action="uninstall"),
                             [_report(False, 40), _report(True, 90)], action="uninstall")
        self.assertTrue(res.batches[0].rolled_back)
        self.assertTrue(adb.ran("pm install -r --user 0 /system/app/x/x.apk"),
                        "卸载回滚要靠系统 APK 装回")


class TestApplyEdges(unittest.TestCase):
    """apply 的边角：dry-run、非法 action、跳过/失败分支、装回找不到 APK、落盘。"""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="airtv-edge-")

    def test_persist_writes_file_and_total_ok(self):
        import glob
        import os
        from unittest.mock import patch

        import airtv.apply as apply_mod
        with patch.object(apply_mod.verify, "run", return_value=_report(True, 95)):
            res = apply_mod.apply(RecAdb(), _plan(["com.a"]), yes=True,
                                  logger=lambda *_: None, out_dir=self.tmp)
        self.assertEqual(res.total_ok(), 1)
        self.assertEqual(len(glob.glob(os.path.join(self.tmp, "apply-*.json"))), 1)

    def test_persist_failure_is_swallowed(self):
        import os
        from unittest.mock import patch

        import airtv.apply as apply_mod
        blocker = os.path.join(self.tmp, "not-a-dir")
        open(blocker, "w").close()
        with patch.object(apply_mod.verify, "run", return_value=_report(True)):
            res = apply_mod.apply(RecAdb(), _plan(["com.a"]), yes=True,
                                  logger=lambda *_: None, out_dir=blocker)
        self.assertFalse(res.aborted, "落盘失败不该影响执行结果")

    def test_dry_run_plan_without_yes_does_nothing(self):
        import airtv.apply as apply_mod
        from airtv.model import Plan, Step
        adb = RecAdb()
        plan = Plan(profile="t", steps=[Step(action="disable", packages=["com.a"])], dry_run=True)
        res = apply_mod.apply(adb, plan, yes=False, logger=lambda *_: None)
        self.assertTrue(res.aborted)
        self.assertEqual(res.abort_reason, "dry-run")
        self.assertEqual(adb.calls, [], "dry-run 不许碰设备")

    def test_unknown_action_raises(self):
        import airtv.apply as apply_mod
        with self.assertRaises(ValueError):
            apply_mod.apply(RecAdb(), _plan(["com.a"]), yes=True, action="explode")

    def test_disable_skip_and_fail(self):
        from unittest.mock import patch

        import airtv.apply as apply_mod
        adb = RecAdb(disable="Error: not installed")
        with patch.object(apply_mod.verify, "run", return_value=_report(True)):
            res = apply_mod.apply(adb, _plan(["com.a"]), yes=True, logger=lambda *_: None)
        self.assertEqual(res.batches[0].skipped, 1)

        adb2 = RecAdb(disable="java.lang.SecurityException: nope")
        with patch.object(apply_mod.verify, "run", return_value=_report(True)):
            res2 = apply_mod.apply(adb2, _plan(["com.b"]), yes=True, logger=lambda *_: None)
        self.assertEqual(len(res2.batches[0].failed), 1)

    def test_uninstall_skip_and_fail(self):
        from unittest.mock import patch

        import airtv.apply as apply_mod
        adb = RecAdb(uninstall="Failure [not installed for 0]")
        with patch.object(apply_mod.verify, "run", return_value=_report(True)):
            res = apply_mod.apply(adb, _plan(["com.a"], action="uninstall"),
                                  yes=True, action="uninstall", logger=lambda *_: None)
        self.assertEqual(res.batches[0].skipped, 1)

        adb2 = RecAdb(uninstall="Failure [DELETE_FAILED_INTERNAL_ERROR]")
        with patch.object(apply_mod.verify, "run", return_value=_report(True)):
            res2 = apply_mod.apply(adb2, _plan(["com.b"], action="uninstall"),
                                   yes=True, action="uninstall", logger=lambda *_: None)
        self.assertEqual(len(res2.batches[0].failed), 1)

    def test_healthy_gate_resets_counter(self):
        from unittest.mock import patch

        import airtv.apply as apply_mod
        adb = RecAdb()
        with patch.object(apply_mod.verify, "run", return_value=_report(True, 95)):
            res = apply_mod.apply(adb, _plan(["com.a"]), yes=True, logger=lambda *_: None)
        self.assertFalse(res.aborted)
        self.assertTrue(res.batches[0].health_ok)

    def test_install_back_without_system_apk(self):
        from unittest.mock import patch

        import airtv.apply as apply_mod
        adb = RecAdb(apk="")
        with patch.object(apply_mod.verify, "run", side_effect=[_report(False), _report(True)]):
            res = apply_mod.apply(adb, _plan(["com.a"], action="uninstall"),
                                  yes=True, action="uninstall", logger=lambda *_: None)
        self.assertTrue(res.batches[0].rolled_back)
        self.assertFalse(adb.ran("pm install"), "没有系统 APK 时不该硬装")


class RestoreAdb:
    """restore 专用假设备：能改状态（启用/装回后当前路径会变）。"""

    serial = "fake"

    def __init__(self, installed=None, disabled=None, system_apk="/system/app/x/x.apk",
                 enable_ok=True, install_out="Success"):
        self.installed = dict(installed or {})
        self.disabled = set(disabled or ())
        self.system_apk = system_apk
        self.enable_ok = enable_ok
        self.install_out = install_out
        self.install_pkg = ""
        self.calls = []

    def shell(self, cmd, timeout=None, retry=True):
        self.calls.append(cmd)
        if cmd == "pm list packages -d":
            return "\n".join("package:%s" % p for p in sorted(self.disabled))
        if cmd.startswith("pm path "):
            path = self.installed.get(cmd.split()[-1])
            return "package:%s" % path if path else ""
        if cmd.startswith("pm enable "):
            pkg = cmd.split()[-1]
            if not self.enable_ok:
                return "Error: nope"
            self.disabled.discard(pkg)
            return "new state: enabled"
        if cmd.startswith("pm install"):
            if "Success" in self.install_out and self.install_pkg:
                self.installed[self.install_pkg] = "/data/app/x-1/base.apk"
            return self.install_out
        if "dumpsys package" in cmd:
            return "codePath=/system/app/x" if self.system_apk else ""
        if cmd.startswith("ls "):
            return self.system_apk
        if cmd.startswith("pm uninstall"):
            return "Success"
        return ""

    def package_path(self, pkg):
        return self.installed.get(pkg, "")

    def push(self, local, remote):
        self.calls.append("push " + remote)
        return True

    def ran(self, needle):
        return any(needle in c for c in self.calls)


class TestRestore(unittest.TestCase):
    """restore 是"可逆"承诺的最后一环：禁用/装回/删副本/预演都要有测试。"""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="airtv-restore-")

    def _snapshot(self, *pkgs):
        return {"id": "t", "packages": [{"name": p, "installed": True} for p in pkgs]}

    def test_create_and_read_back(self):
        import glob
        import json
        import os

        from airtv import restore
        from airtv.model import DeviceProfile, PackageEntry
        adb = RestoreAdb(installed={"com.a": "/system/app/a/a.apk"})
        prof = DeviceProfile(serial="s", model="M", brand="B", android="6.0.1", sdk=23)
        entries = [PackageEntry(name="com.a", path="/system/app/a/a.apk", risk="green")]
        path = restore.create(adb, prof, entries, self.tmp)
        self.assertTrue(os.path.exists(path))
        data = json.load(open(path, encoding="utf-8"))
        self.assertEqual(data["device"]["model"], "M")
        self.assertEqual(data["packages"][0]["name"], "com.a")
        self.assertEqual(len(glob.glob(os.path.join(self.tmp, "snapshot-*.json"))), 1)

    def test_list_latest_load(self):
        import json
        import os

        from airtv import restore
        for name in ("snapshot-20260101-000000-a.json", "snapshot-20260102-000000-b.json"):
            json.dump({"id": name, "packages": []}, open(os.path.join(self.tmp, name), "w"))
        self.assertEqual(len(restore.list_all(self.tmp)), 2)
        self.assertTrue(restore.latest_path(self.tmp).endswith("b.json"))
        self.assertEqual(restore.load(restore.latest_path(self.tmp))["id"],
                         "snapshot-20260102-000000-b.json")

    def test_preview_covers_four_states(self):
        from airtv import restore
        snap = {"packages": [
            {"name": "gone", "installed": True},       # 快照已装、当前缺失 → 装回
            {"name": "off", "installed": False},       # 快照已卸、当前被禁 → 启用
            {"name": "back", "installed": False},      # 快照已卸、当前已装 → 跳过
            {"name": "same", "installed": True},       # 一致 → 跳过
        ]}
        adb = RestoreAdb(installed={"off": "/system/app/o.apk",
                                    "back": "/data/app/b.apk",
                                    "same": "/system/app/s.apk"},
                         disabled={"off"})
        rows = {r["package"]: r["action"] for r in restore.preview(adb, snap)}
        self.assertIn("装回", rows["gone"])
        self.assertIn("启用", rows["off"])
        self.assertIn("跳过", rows["back"])
        self.assertIn("跳过", rows["same"])

    def test_restore_enables_disabled(self):
        from airtv import restore
        adb = RestoreAdb(installed={"com.a": "/system/app/a/a.apk"}, disabled={"com.a"})
        out = restore.restore(adb, self._snapshot("com.a"), logger=lambda *_: None)
        self.assertEqual(out["com.a"], "已启用")
        self.assertTrue(adb.ran("pm enable com.a"))
        self.assertFalse(adb.ran("pm install"), "只是禁用，不该动 APK")

    def test_restore_enable_failure_reported(self):
        from airtv import restore
        adb = RestoreAdb(installed={"com.a": "/system/app/a/a.apk"}, disabled={"com.a"},
                         enable_ok=False)
        out = restore.restore(adb, self._snapshot("com.a"), logger=lambda *_: None)
        self.assertIn("启用失败", out["com.a"])

    def test_restore_skips_installed(self):
        from airtv import restore
        adb = RestoreAdb(installed={"com.a": "/system/app/a/a.apk"})
        out = restore.restore(adb, self._snapshot("com.a"), logger=lambda *_: None)
        self.assertEqual(out["com.a"], "已安装，跳过")

    def test_restore_missing_system_apk(self):
        from airtv import restore
        adb = RestoreAdb(system_apk="")
        out = restore.restore(adb, self._snapshot("com.a"), logger=lambda *_: None)
        self.assertEqual(out["com.a"], "找不到系统分区 APK")

    def test_restore_dry_run_changes_nothing(self):
        from airtv import restore
        adb = RestoreAdb()
        out = restore.restore(adb, self._snapshot("com.a"), dry_run=True, logger=lambda *_: None)
        self.assertIn("[dry-run]", out["com.a"])
        self.assertFalse(adb.ran("pm install"))

    def test_restore_reinstalls_and_drops_copy(self):
        from airtv import restore
        adb = RestoreAdb()
        adb.install_pkg = "com.a"
        out = restore.restore(adb, self._snapshot("com.a"), logger=lambda *_: None)
        self.assertEqual(out["com.a"], "已还原")
        self.assertTrue(adb.ran("pm install -r --user 0 /system/app/x/x.apk"))
        self.assertTrue(adb.ran("pm uninstall com.a"), "装回后要删掉 /data/app 副本")

    def test_restore_install_failure_reported(self):
        from airtv import restore
        adb = RestoreAdb(install_out="Failure [INSTALL_FAILED_VERSION_DOWNGRADE]")
        out = restore.restore(adb, self._snapshot("com.a"), logger=lambda *_: None)
        self.assertIn("装回失败", out["com.a"])

    def test_create_with_mirror_pushes_to_device(self):
        from airtv import restore
        from airtv.model import DeviceProfile, PackageEntry
        adb = RestoreAdb()
        path = restore.create(adb, DeviceProfile(model="M"), [PackageEntry(name="com.a")],
                              self.tmp, mirror=True)
        self.assertTrue(adb.ran("push /sdcard/.airtv/snapshot-"))
        self.assertTrue(path.endswith(".json"))

    def test_mirror_failure_is_silent(self):
        from airtv import restore

        class NoPush(RestoreAdb):
            def push(self, local, remote):
                raise RuntimeError("device offline")

        path = restore.create(NoPush(), __import__("airtv.model", fromlist=["DeviceProfile"]).DeviceProfile(),
                              [], self.tmp, mirror=True)
        self.assertTrue(path.endswith(".json"), "镜像失败不该让快照生成失败")

    def test_list_all_missing_dir_and_corrupt_file(self):
        import os

        from airtv import restore
        self.assertEqual(restore.list_all(os.path.join(self.tmp, "nope")), [])
        bad = os.path.join(self.tmp, "snapshot-bad.json")
        open(bad, "w").write("{ not json")
        self.assertEqual(restore.list_all(self.tmp), [], "坏文件要跳过，不能抛")

    def test_preview_restore_when_missing(self):
        from airtv import restore
        adb = RestoreAdb()
        rows = restore.preview(adb, {"packages": [{"name": "gone", "installed": False}]})
        self.assertIn("还原", rows[0]["action"])

    def test_preview_only_filter(self):
        from airtv import restore
        adb = RestoreAdb(installed={"com.a": "/system/app/a.apk", "com.b": "/system/app/b.apk"})
        rows = restore.preview(adb, self._snapshot("com.a", "com.b"), only=["com.a"])
        self.assertEqual([r["package"] for r in rows], ["com.a"])

    def test_restore_dry_run_on_disabled(self):
        from airtv import restore
        adb = RestoreAdb(installed={"com.a": "/system/app/a.apk"}, disabled={"com.a"})
        out = restore.restore(adb, self._snapshot("com.a"), dry_run=True, logger=lambda *_: None)
        self.assertIn("[dry-run]", out["com.a"])
        self.assertFalse(adb.ran("pm enable"))

    def test_restore_only_filter(self):
        from airtv import restore
        adb = RestoreAdb(installed={"com.a": "/system/app/a.apk", "com.b": "/system/app/b.apk"})
        out = restore.restore(adb, self._snapshot("com.a", "com.b"),
                              only=["com.b"], logger=lambda *_: None)
        self.assertEqual(list(out), ["com.b"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

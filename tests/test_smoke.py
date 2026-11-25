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

from tvops import dns, plan as plan_mod
from tvops.model import DeviceProfile, PackageEntry, Plan, Step
from tvops.risk import Classifier, FORBIDDEN, GREEN, RED, YELLOW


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
        from tvops.adapters import launcher as L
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
        data = b"tvops-test-payload"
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
        from tvops.apply import parse_disable_result
        self.assertEqual(
            parse_disable_result("Package com.stv.bootadmanager new state: disabled-user"),
            "ok")

    def test_parse_skip(self):
        from tvops.apply import parse_disable_result
        self.assertEqual(parse_disable_result("Failure [not installed for 0]"), "skip")
        self.assertEqual(parse_disable_result("Unknown package: com.x"), "skip")

    def test_parse_fail(self):
        from tvops.apply import parse_disable_result
        self.assertEqual(
            parse_disable_result("Error: java.lang.SecurityException: Cannot disable"), "fail")

    def test_default_action_is_disable(self):
        import inspect
        from tvops.apply import apply as apply_fn
        self.assertEqual(inspect.signature(apply_fn).parameters["action"].default, "disable")

    def test_apply_refuses_forbidden_even_if_plan_is_corrupt(self):
        """纵深防御：计划文件被改坏也不能碰硬禁包。"""
        from tvops import apply as apply_mod
        plan = Plan(profile="t", dry_run=False,
                    steps=[Step("disable_user0", ["com.android.systemui"], 1, False)])
        exe = FakeAdb({})
        res = apply_mod.apply(exe, plan, yes=True, health_check=False, out_dir="/tmp/tvops-t")
        self.assertIn("com.android.systemui", res.batches[0].failed)
        self.assertEqual(exe.calls, [], "硬禁包不应产生任何 pm 调用")


class TestSignaturePin(unittest.TestCase):
    def test_parse_fingerprint(self):
        from tvops import sigcheck
        text = "    signatures=PackageSignatures{91bd6a5 [A1B2C3D4]}\n"
        self.assertEqual(sigcheck.parse_fingerprint(text), "a1b2c3d4")

    def test_parse_fingerprint_absent(self):
        from tvops import sigcheck
        self.assertEqual(sigcheck.parse_fingerprint("no such field"), "")

    def test_verdict_matrix(self):
        from tvops import sigcheck
        self.assertEqual(sigcheck.verdict(None, "", "")[0], "unknown")
        self.assertEqual(sigcheck.verdict(None, "", "aa")[0], "new")
        self.assertEqual(sigcheck.verdict("aa", "", "aa")[0], "ok")
        self.assertEqual(sigcheck.verdict("aa", "", "bb")[0], "changed")
        self.assertEqual(sigcheck.verdict("aa", "bb", "bb")[0], "ok", "--expect 优先于本地记录")

    def test_record_then_verify(self):
        import tempfile
        from tvops import sigcheck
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
        from tvops import sigcheck
        with tempfile.TemporaryDirectory() as d:
            sigcheck.verify_or_record(
                FakeAdb({"dumpsys": "signatures=PackageSignatures{a [1111]"}), "p", d)
            r = sigcheck.verify_or_record(
                FakeAdb({"dumpsys": "signatures=PackageSignatures{b [2222]"}), "p", d)
            self.assertEqual(r["status"], "changed")
            self.assertIn("签名指纹变了", r["message"])


class TestHandoverGuard(unittest.TestCase):
    def test_proxy_residue_is_hard_fail(self):
        from tvops import handover
        adb = FakeAdb({"http_proxy": "192.168.0.101:8889"})
        checks = handover.residue(adb)
        proxy = [c for c in checks if "代理" in c.name][0]
        self.assertFalse(proxy.passed)
        self.assertTrue(proxy.hard)

    def test_clean_proxy_passes(self):
        from tvops import handover
        adb = FakeAdb({"http_proxy": ":0", "persist.adb.tcp.port": "",
                       "settings get global adb_enabled": "1"})
        checks = handover.residue(adb)
        self.assertTrue([c for c in checks if "代理" in c.name][0].passed)

    def test_refuse_close_when_residue(self):
        from tvops import handover
        adb = FakeAdb({"http_proxy": "192.168.0.101:8889"})
        r = handover.close_adb(adb, yes=True, logger=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertIn("代理", str(r["error"]))
        self.assertNotIn("settings put global adb_enabled 0", adb.calls,
                         "有遗留时不允许真的去关 ADB")

    def test_dry_run_touches_nothing(self):
        from tvops import handover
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
        from tvops.install import explain_failure
        msg = explain_failure("Failure [INSTALL_FAILED_OLDER_SDK]")
        self.assertIn("legacy", msg)

    def test_verification_failure_gives_setting(self):
        from tvops.install import explain_failure
        msg = explain_failure("Failure [INSTALL_FAILED_VERIFICATION_FAILURE]")
        self.assertIn("verifier_verify_adb_installs", msg)

    def test_update_incompatible_warns_not_to_uninstall(self):
        from tvops.install import explain_failure
        msg = explain_failure("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]")
        self.assertIn("不要直接卸载", msg)

    def test_unknown_passthrough(self):
        from tvops.install import explain_failure
        self.assertIn("boom", explain_failure("boom"))

    def test_missing_apk_refused(self):
        from tvops import install as installer
        r = installer.install_apk(FakeAdb({}), "definitely-not-here.apk",
                                  logger=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertIn("不存在", r["message"])

    def test_non_apk_refused(self):
        import tempfile
        from tvops import install as installer
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
            p = f.name
        try:
            r = installer.install_apk(FakeAdb({}), p, logger=lambda *_: None)
            self.assertFalse(r["ok"])
            self.assertIn(".apk", r["message"])
        finally:
            os.remove(p)


if __name__ == "__main__":
    unittest.main(verbosity=2)

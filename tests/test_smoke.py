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


if __name__ == "__main__":
    unittest.main(verbosity=2)

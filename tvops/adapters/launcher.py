"""桌面适配器：把 9 个桌面项目统一成一个接口。

设计要点：
1. **数据驱动**——项目差异写在 profiles/launchers.json，不在代码里堆 if/else
2. **包名可空**——安装前后对比 pm list packages 自动反查，不依赖预知包名
3. **校验优先**——有 sha256 就强制校验，没有则明确告警（不静默放行）
4. **失败可退**——set_home 前必须记录 original_home，rollback 才能生效

不做的事：不清理包、不改 profile、不写桌面代码。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .. import recon
from ..model import Check

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(ROOT, "profiles", "launchers.json")


def registry_path() -> str:
    return REGISTRY


def load_registry(path: Optional[str] = None) -> Dict:
    p = path or REGISTRY
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def all_specs(path: Optional[str] = None, kind: str = "") -> List["LauncherSpec"]:
    data = load_registry(path)
    out = [LauncherSpec.from_dict(d) for d in data.get("launchers", [])]
    if kind:
        out = [s for s in out if s.type == kind]
    return out


def get_spec(key: str, path: Optional[str] = None) -> Optional["LauncherSpec"]:
    for s in all_specs(path):
        if s.key == key:
            return s
    return None


@dataclass
class LauncherSpec:
    key: str
    name: str
    type: str = "launcher"
    repo: str = ""
    releases_page: str = ""
    package: str = ""
    min_sdk: int = 21
    max_sdk: int = 0
    home_guard: bool = False
    requires: List[str] = field(default_factory=list)
    notes: str = ""
    variants: Dict[str, Dict] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: Dict) -> "LauncherSpec":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in allowed})

    def variant(self, name: str = "standard") -> Optional[Dict]:
        return self.variants.get(name) or self.variants.get("standard")

    def default_variant(self) -> str:
        if "standard" in self.variants:
            return "standard"
        return next(iter(self.variants), "")


# ---------------- 通用适配器 ----------------

class GenericLauncher:
    """所有桌面项目共用一套流程，差异由 spec 提供。"""

    def __init__(self, spec: LauncherSpec):
        self.spec = spec

    # --- 前置检查 ---

    def check_prereq(self, sdk: int, variant: str = "standard") -> List[Check]:
        v = self.spec.variant(variant) or {}
        min_sdk = int(v.get("min_sdk") or self.spec.min_sdk or 0)
        checks = [
            Check("Android 版本", sdk >= min_sdk,
                  f"设备 SDK {sdk} / 要求 ≥ {min_sdk}", hard=True,
                  fix=f"该版本需 Android {min_sdk}+；降级试 lite 版或换项目"),
            Check("有可用 APK", bool(v.get("url")),
                  "直链已配置" if v.get("url") else "未配置下载直链，需手动提供",
                  hard=False,
                  fix="从 releases_page 手动下载，或用 --apk 指定本地文件"),
            Check("需自行构建", not v.get("build_required"),
                  "需自行构建（无预编译包）" if v.get("build_required") else "有预编译包",
                  hard=True,
                  fix="该项目不提供二进制，需 JDK+Android SDK 自行编译"),
        ]
        return checks

    # --- 下载与校验 ---

    def fetch(self, cache_dir: str, variant: str = "standard",
              local_apk: str = "", logger=print) -> Tuple[Optional[str], str]:
        """返回 (本地路径, 说明)。校验失败返回 (None, 原因)。"""
        v = self.spec.variant(variant) or {}

        if local_apk:
            if not os.path.exists(local_apk):
                return None, f"本地文件不存在: {local_apk}"
            ok, msg = self._verify(local_apk, v.get("sha256"))
            return (local_apk, "使用本地文件") if ok else (None, msg)

        url = v.get("url")
        if not url:
            return None, "未配置直链，请从 %s 手动下载后用 --apk 指定" % (
                self.spec.releases_page or self.spec.repo)

        os.makedirs(cache_dir, exist_ok=True)
        fname = url.rsplit("/", 1)[-1].split("?")[0] or (self.spec.key + ".apk")
        dest = os.path.join(cache_dir, fname)
        if os.path.exists(dest):
            ok, msg = self._verify(dest, v.get("sha256"))
            if ok:
                logger(f"  缓存命中: {dest}")
                return dest, "缓存"
            logger(f"  缓存校验失败({msg})，重新下载")

        logger(f"  下载 {url}")
        try:
            self._download(url, dest)
        except (urllib.error.URLError, OSError) as e:
            return None, "下载失败: %s" % e

        ok, msg = self._verify(dest, v.get("sha256"))
        if not ok:
            try:
                os.remove(dest)
            except OSError:
                pass
            return None, msg
        return dest, "下载完成"

    @staticmethod
    def _download(url: str, dest: str) -> None:
        tmp = dest + ".part"
        req = urllib.request.Request(url, headers={"User-Agent": "tvops/0.1"})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
        os.replace(tmp, dest)

    @staticmethod
    def _verify(path: str, expect: Optional[str]) -> Tuple[bool, str]:
        if not expect:
            return True, "未提供 sha256，跳过校验（建议补上）"
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        actual = h.hexdigest()
        if actual.lower() == expect.lower():
            return True, "sha256 校验通过"
        return False, "sha256 不匹配：期望 %s… 实际 %s…" % (expect[:12], actual[:12])

    # --- 安装 ---

    def install(self, adb, apk: str, logger=print) -> Tuple[bool, str, str]:
        """返回 (成功, 包名, 说明)。包名靠安装前后 diff 反查。"""
        before = set(recon.list_packages(adb).keys())
        ok, out = adb.install(apk)
        after = set(recon.list_packages(adb).keys())
        new = sorted(after - before)

        if ok:
            pkg = new[0] if len(new) == 1 else (self.spec.package or "")
            if not pkg:
                return True, "", "安装成功但无法确定包名，请手动指定"
            return True, pkg, "安装成功%s" % ("（新装 %s）" % pkg if new else "（覆盖安装）")

        if "INSTALL_FAILED_VERIFICATION_FAILURE" in out:
            return False, "", (
                "固件拒绝安装（签名校验）。两种解法：\n"
                "  ① 关校验后重试：settings put global verifier_verify_adb_installs 0\n"
                "  ② 换 Guard 变体（不声明 HOME）：--variant guard"
            )
        if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in out:
            return False, "", (
                "签名不一致。不要直接卸载（会丢设置和授权），"
                "先找原签名密钥，或换 Guard 变体"
            )
        return False, "", out[:300] or "安装失败（无输出）"

    # --- 接管 Home ---

    def find_launcher_component(self, adb, pkg: str) -> str:
        """找一个 Activity 组件名，优先满足 MAIN+LAUNCHER。"""
        if not pkg:
            return ""
        out = adb.shell(
            "dumpsys package %s | grep -E '%s/[A-Za-z0-9_.$]+'" % (pkg, re.escape(pkg)), 30)
        cands = re.findall(r"(%s/[A-Za-z0-9_.$]+)" % re.escape(pkg), out)
        # 优先 .MainActivity / .ui.*Launcher
        for c in cands:
            if c.lower().endswith(("mainactivity", "launcher")):
                return c
        return cands[0] if cands else "%s/.MainActivity" % pkg

    def set_home(self, adb, pkg: str, sdk: int = 0) -> Tuple[bool, str]:
        comp = self.find_launcher_component(adb, pkg)
        if not comp:
            return False, "未取到组件名"
        out = adb.shell("cmd package set-home-activity %s" % comp, 30)
        low = out.lower()
        if "unknown command" in low or "not found" in low:
            return False, (
                "系统不支持 cmd package set-home-activity（Android 6 及更早）。\n"
                "  请手动：按遥控器主页键 → 选择「%s」→ 始终" % (self.spec.name or pkg))
        if "error" in low or "exception" in low:
            return False, out[:200]
        return True, "已设为默认桌面：%s" % comp

    def rollback(self, adb, original_home: str) -> Tuple[bool, str]:
        if not original_home:
            return False, "没有记录原桌面，无法自动回滚（请在电视设置里手动选回）"
        out = adb.shell("cmd package set-home-activity %s" % original_home, 30)
        return ("error" not in out.lower()), out[:200] or "已恢复"

    # --- 验证（三层） ---

    def verify(self, adb, pkg: str, original_home: str = "") -> List[Check]:
        checks: List[Check] = []

        # L1 安装
        path = adb.package_path(pkg) if pkg else ""
        checks.append(Check("L1 已安装", bool(path), path or "pm path 为空", hard=True,
                            fix="安装未生效，检查 APK 与架构兼容性"))

        # L2 生效：当前焦点是否为该桌面
        focus = adb.shell("dumpsys window windows | grep mCurrentFocus", 20)
        on_top = bool(pkg) and pkg in focus
        checks.append(Check("L2 已接管前台", on_top,
                            focus.strip()[:100] or "无焦点", hard=False,
                            fix="按一次主页键，或检查无障碍/守护授权"))

        # L3 持久：默认 Home 解析结果
        home = adb.shell(
            "cmd package resolve-activity --brief -a android.intent.action.MAIN "
            "-c android.intent.category.HOME", 25)
        persistent = bool(pkg) and pkg in home
        checks.append(Check("L3 默认桌面", persistent, (home.strip()[:120] or "未取到"),
                            hard=False,
                            fix="需重启后再验证；部分固件重启会重置 Home"))
        return checks

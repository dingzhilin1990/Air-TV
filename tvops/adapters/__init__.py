"""适配层：对接外部世界（桌面项目、厂商差异）。

规则（见 docs/REFACTOR-PLAN.md 第五节）：
- 适配器不得 import workflows（插件契约，抄 CleanYourTV）
- 元数据放 profiles/launchers.json，改配置不改代码
"""
from .launcher import GenericLauncher, LauncherSpec, load_registry, registry_path

__all__ = ["GenericLauncher", "LauncherSpec", "load_registry", "registry_path"]

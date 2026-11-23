"""编排层：把领域能力串成可组合的业务流程。

规则：workflow 可调 domain / capabilities / adapters，但不得反向被依赖。
"""
from . import reskin

__all__ = ["reskin"]

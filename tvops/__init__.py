"""TVOps — Android TV 治理控制台。"""
import sys

__version__ = "0.2.1"
__all__ = ["__version__"]


def _force_utf8() -> None:
    """Windows 重定向/管道下默认编码是 cp936/cp1252，输出 emoji 会直接抛
    UnicodeEncodeError。只在非交互时改写为标准 UTF-8；真正的控制台交给系统处理。

    放在包导入时执行，覆盖 CLI、库调用和测试三条入口——0.2.0 只在 main() 里加，
    结果 CI 的 Windows 作业当场红了。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_force_utf8()

"""Air-TV — Android TV 治理控制台。"""
import sys

__version__ = "0.6.4"
__all__ = ["__version__"]

_PROBE = "▶✅⛔"


def _force_utf8() -> None:
    """保证输出不会因编码崩掉。

    踩过两次：
      1. 0.2.0 只在 CLI 入口加守卫，库调用和测试没保护 → CI 红
      2. 0.2.1 用 `isatty()` 判断，但 Windows 上 `> NUL` 时 NUL 是字符设备，
         `isatty()` 返回 **True**，守卫被跳过 → 仍然 cp1252 崩

    所以现在不猜"是不是控制台"，直接**探测当前编码能不能写出 emoji**：
    能写就不动（正常的 UTF-8 控制台保持原样），不能写就切 UTF-8；
    连 reconfigure 都不支持时，至少把错误处理改成 replace，保证不抛异常。
    """
    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", "") or "ascii")
        try:
            _PROBE.encode(enc)
            continue
        except (LookupError, UnicodeEncodeError):
            pass
        reconf = getattr(stream, "reconfigure", None)
        if reconf is not None:
            try:
                reconf(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                try:
                    reconf(errors="replace")
                except (ValueError, OSError):
                    pass


_force_utf8()

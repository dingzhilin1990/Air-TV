"""二维码：把带 token 的控制台地址变成可扫的图。

实现来自 `airtv/vendor/qrcodegen.py`（nayuki，MIT），不引 PyPI 依赖。
两种输出：`svg()` 给浏览器看，`ascii()` 给终端扫。
"""
from __future__ import annotations

try:                                    # 装了 air-tv[qr] 就用 PyPI 版
    from qrcodegen import QrCode        # type: ignore[import-not-found]
except ImportError:                     # 默认走内联版，零依赖可用
    from .vendor.qrcodegen import QrCode


def _encode(text: str) -> QrCode:
    return QrCode.encode_text(text, QrCode.Ecc.LOW)


def svg(text: str, border: int = 4, scale: int = 8) -> str:
    """紧凑的 SVG（同一行连续黑块合成一个 rect）。"""
    qr = _encode(text)
    size = qr.get_size()
    dim = (size + border * 2) * scale
    parts = []
    for y in range(size):
        x = 0
        while x < size:
            if not qr.get_module(x, y):
                x += 1
                continue
            start = x
            while x < size and qr.get_module(x, y):
                x += 1
            parts.append("M%d %dh%dv%dh-%dz" % (
                (start + border) * scale, (y + border) * scale,
                (x - start) * scale, scale, (x - start) * scale))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
            'viewBox="0 0 %d %d" shape-rendering="crispEdges">'
            '<rect width="100%%" height="100%%" fill="#fff"/>'
            '<path fill="#0B1A2B" d="%s"/></svg>') % (dim, dim, dim, dim, "".join(parts))


def ascii(text: str, border: int = 2, ansi: bool = None) -> str:
    """终端二维码。

    深色终端里"黑块+空白"会反相，扫描器认不出。所以终端下用 ANSI 背景色
    把白位画成白块、黑位画成黑块；重定向到文件时退回字符块。
    """
    import sys
    if ansi is None:
        ansi = bool(getattr(sys.stdout, "isatty", lambda: False)())
    qr = _encode(text)
    size = qr.get_size()
    if ansi:
        dark, light = "\x1b[40m  \x1b[0m", "\x1b[47m  \x1b[0m"
        blank = light * (size + border * 2)
        lines = [blank] * border
        for y in range(size):
            row = "".join(dark if qr.get_module(x, y) else light for x in range(size))
            lines.append(light * border + row + light * border)
        lines.extend([blank] * border)
        return "\n".join(lines)

    blank = "  " * (size + border * 2)
    lines = [blank] * border
    for y in range(size):
        row = "".join("  " if not qr.get_module(x, y) else "██" for x in range(size))
        lines.append("  " * border + row + "  " * border)
    lines.extend([blank] * border)
    return "\n".join(lines)

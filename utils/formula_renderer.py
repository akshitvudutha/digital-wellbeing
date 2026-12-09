"""Offline SVG formula renderer built over matplotlib mathtext with memory caching."""
from __future__ import annotations

import io
from collections import OrderedDict
from typing import Optional

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from core.logger import logger


_SVG_CACHE: OrderedDict[tuple[str, str, int], bytes] = OrderedDict()
_MAX_CACHE = 256


def normalize_mathtext(expr: str) -> str:
    """Normalize plain or LaTeX expressions into matplotlib-compatible $...$ mathtext."""
    text = (expr or "").strip()
    if not text:
        return ""
    if text.startswith("$") and text.endswith("$") and len(text) >= 2:
        return text
    # Escape characters only lightly; replace common unicode symbols for clean rendering
    text = (
        text.replace("π", r"\pi ")
        .replace("θ", r"\theta ")
        .replace("α", r"\alpha ")
        .replace("β", r"\beta ")
        .replace("γ", r"\gamma ")
        .replace("Δ", r"\Delta ")
        .replace("λ", r"\lambda ")
        .replace("μ", r"\mu ")
        .replace("ω", r"\omega ")
        .replace("Ω", r"\Omega ")
        .replace("±", r"\pm ")
        .replace("×", r"\times ")
        .replace("÷", r"\div ")
        .replace("≤", r"\leq ")
        .replace("≥", r"\geq ")
        .replace("≠", r"\neq ")
        .replace("∞", r"\infty ")
        .replace("→", r"\rightarrow ")
        .replace("∫", r"\int ")
        .replace("∑", r"\sum ")
    )
    return f"${text}$"


def render_formula_svg(expression: str, color: str = "#F8FAFC", dpi: int = 150) -> Optional[bytes]:
    """Render an expression to SVG bytes using matplotlib mathtext. Returns None on parse failure."""
    normalized = normalize_mathtext(expression)
    if not normalized:
        return None

    key = (normalized, color, dpi)
    if key in _SVG_CACHE:
        _SVG_CACHE.move_to_end(key)
        return _SVG_CACHE[key]

    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib.font_manager import FontProperties
        from matplotlib.mathtext import math_to_image

        buf = io.BytesIO()
        prop = FontProperties(size=13)
        math_to_image(normalized, buf, prop=prop, dpi=dpi, format="svg", color=color)
        svg_bytes = buf.getvalue()
        _SVG_CACHE[key] = svg_bytes
        if len(_SVG_CACHE) > _MAX_CACHE:
            _SVG_CACHE.popitem(last=False)
        return svg_bytes
    except ImportError as exc:
        logger.warning("Formula rendering unavailable (matplotlib not installed): %s", exc)
        return None
    except Exception as exc:
        # Usually malformed user mathtext; the caller falls back to plain text.
        logger.debug("Formula render failed for %r: %s", normalized, exc)
        return None


def render_formula_pixmap(
    expression: str,
    color: str = "#F8FAFC",
    dpi: int = 160,
    max_width: Optional[int] = None,
) -> Optional[QPixmap]:
    """Render an expression directly to a transparent crisp QPixmap."""
    svg_bytes = render_formula_svg(expression, color=color, dpi=dpi)
    if not svg_bytes:
        return None
    renderer = QSvgRenderer(QByteArray(svg_bytes))
    if not renderer.isValid():
        return None
    default_size = renderer.defaultSize()
    if default_size.isEmpty():
        return None
    w = default_size.width()
    h = default_size.height()
    if max_width and w > max_width:
        scale = max_width / float(w)
        w = max_width
        h = max(1, int(round(h * scale)))

    pixmap = QPixmap(w, h)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    return pixmap

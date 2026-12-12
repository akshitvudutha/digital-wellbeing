"""Digital Rough Notebook widget with freehand drawing, shapes, text, math expressions, undo/redo & PDF/PNG export."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QKeySequence,
    QPixmap,
    QShortcut,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyRoughPage
from database.repository import Repository
from ui.icons import get_icon
from ui.theme import ThemeManager
from ui.widgets.flow_layout import FlowLayout
from utils.formula_renderer import render_formula_pixmap


_PEN_COLORS = [
    ("Ink Auto", "auto"),
    ("Emerald", "#10B981"),
    ("Blue", "#3B82F6"),
    ("Amber", "#F59E0B"),
    ("Red", "#EF4444"),
    ("Purple", "#8B5CF6"),
]


class RoughCanvasWidget(QWidget):
    """Interactive vector scratchpad supporting pen, highlighter, eraser, shapes, text, math, undo/redo & export."""

    items_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(600, 480)
        self.resize(960, 740)
        self.setMouseTracking(True)
        self._viewport_size = (960, 740)
        self._hover_pt: Optional[QPointF] = None
        self._erase_undo_pushed = False

        self._items: list[dict] = []
        self._undo_stack: list[list[dict]] = []
        self._redo_stack: list[list[dict]] = []

        self._tool = "pen"  # pen | highlighter | eraser | line | rect | ellipse | arrow | text | math
        self._color = "auto"
        self._pen_size = 3
        self._bg_style = "grid"

        self._active_draft: Optional[dict] = None
        self._dragging = False
        self._last_pt: Optional[QPointF] = None

    # ─── Tool & State Setters ───────────────────────────────────────────────

    def set_tool(self, tool: str) -> None:
        self._tool = tool
        self._hover_pt = None
        self.update()
        if tool == "eraser":
            self.setCursor(Qt.CursorShape.BlankCursor)
        elif tool in ("text", "math"):
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def set_color(self, color: str) -> None:
        self._color = color

    def set_pen_size(self, size: int) -> None:
        self._pen_size = max(1, int(size))
        self.update()

    def eraser_radius(self) -> float:
        return max(8.0, self._pen_size * 3.0)

    def _content_bounds(self) -> tuple[float, float]:
        right = bottom = 0.0
        for item in self._items:
            t = item.get("type")
            if t in ("pen", "highlighter"):
                for x, y in item.get("points", []):
                    right, bottom = max(right, x), max(bottom, y)
            elif t in ("line", "rect", "ellipse", "arrow"):
                right = max(right, item["x1"], item["x2"])
                bottom = max(bottom, item["y1"], item["y2"])
            elif t in ("text", "math"):
                right = max(right, item.get("x", 0) + 300)
                bottom = max(bottom, item.get("y", 0) + 120)
        return right, bottom

    def fit_to_viewport(self, width: int, height: int) -> None:
        """Fill the visible area, and keep growing downward so there's always room to write."""
        self._viewport_size = (max(200, width), max(200, height))
        right, bottom = self._content_bounds()
        w = int(max(self._viewport_size[0], right + 60))
        h = int(max(self._viewport_size[1], bottom + 320))
        if (w, h) != (self.width(), self.height()):
            self.setFixedSize(w, h)

    def _grow_if_needed(self, pt: QPointF) -> None:
        if pt.y() > self.height() - 160 or pt.x() > self.width() - 40:
            self.setFixedSize(int(max(self.width(), pt.x() + 120)), int(max(self.height(), pt.y() + 400)))

    def set_background_style(self, style: str) -> None:
        self._bg_style = style
        self.update()

    def load_items(self, items: list[dict], background_style: str = "grid") -> None:
        self._items = copy.deepcopy(items) if items else []
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._bg_style = background_style
        self._active_draft = None
        self.fit_to_viewport(*self._viewport_size)
        self.update()

    def export_items(self) -> list[dict]:
        return copy.deepcopy(self._items)

    def _push_undo(self) -> None:
        self._undo_stack.append(copy.deepcopy(self._items))
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append(copy.deepcopy(self._items))
        self._items = self._undo_stack.pop()
        self.items_changed.emit()
        self.update()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append(copy.deepcopy(self._items))
        self._items = self._redo_stack.pop()
        self.items_changed.emit()
        self.update()

    def clear_page(self) -> None:
        if not self._items:
            return
        self._push_undo()
        self._items.clear()
        self.items_changed.emit()
        self.update()

    def add_text_item(self, pos: QPointF, text: str) -> None:
        if not text.strip():
            return
        self._push_undo()
        self._items.append({
            "type": "text",
            "x": round(pos.x(), 1),
            "y": round(pos.y(), 1),
            "text": text.strip(),
            "color": self._color,
            "size": max(13, self._pen_size * 4),
        })
        self.items_changed.emit()
        self.update()

    def add_math_item(self, pos: QPointF, expr: str) -> None:
        if not expr.strip():
            return
        self._push_undo()
        self._items.append({
            "type": "math",
            "x": round(pos.x(), 1),
            "y": round(pos.y(), 1),
            "expr": expr.strip(),
            "color": self._color,
        })
        self.items_changed.emit()
        self.update()

    # ─── Mouse Drawing Handlers ─────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pt = event.position()

        if self._tool == "text":
            txt, ok = QInputDialog.getMultiLineText(self, "Insert Text", "Note text:")
            if ok and txt.strip():
                self.add_text_item(pt, txt)
            return

        if self._tool == "math":
            expr, ok = QInputDialog.getText(
                self,
                "Insert Math Expression",
                r"Enter math / LaTeX (e.g. \int_0^1 x^2 dx = \frac{1}{3}):",
            )
            if ok and expr.strip():
                self.add_math_item(pt, expr)
            return

        if self._tool == "eraser":
            self._erase_undo_pushed = False
            self._dragging = True
            self._erase_near(pt)
            return

        self._dragging = True
        self._last_pt = pt
        if self._tool in ("pen", "highlighter"):
            self._active_draft = {
                "type": self._tool,
                "color": "#F59E0B" if (self._tool == "highlighter" and self._color == "auto") else self._color,
                "size": (self._pen_size * 4 if self._tool == "highlighter" else self._pen_size),
                "points": [[round(pt.x(), 1), round(pt.y(), 1)]],
            }
        else:
            self._active_draft = {
                "type": self._tool,
                "color": self._color,
                "size": self._pen_size,
                "x1": round(pt.x(), 1),
                "y1": round(pt.y(), 1),
                "x2": round(pt.x(), 1),
                "y2": round(pt.y(), 1),
            }
        self.update()

    def mouseMoveEvent(self, event) -> None:
        pt = event.position()
        if self._tool == "eraser":
            self._hover_pt = pt
            self.update()
        if not self._dragging:
            return
        self._grow_if_needed(pt)
        if self._tool == "eraser":
            self._erase_near(pt)
            return
        if self._active_draft is None:
            return
        if self._tool in ("pen", "highlighter"):
            pts = self._active_draft["points"]
            if pts:
                dx = pt.x() - pts[-1][0]
                dy = pt.y() - pts[-1][1]
                if dx * dx + dy * dy >= 2.25:
                    pts.append([round(pt.x(), 1), round(pt.y(), 1)])
        else:
            self._active_draft["x2"] = round(pt.x(), 1)
            self._active_draft["y2"] = round(pt.y(), 1)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self._tool == "eraser":
                if self._erase_undo_pushed:
                    self.items_changed.emit()
                self._erase_undo_pushed = False
                return
            if self._active_draft is not None:
                self._push_undo()
                self._items.append(self._active_draft)
                self._active_draft = None
                self.items_changed.emit()
                self.update()

    def leaveEvent(self, event) -> None:
        self._hover_pt = None
        self.update()
        super().leaveEvent(event)

    def _erase_near(self, pt: QPointF, radius: Optional[float] = None) -> None:
        radius = self.eraser_radius() if radius is None else radius
        px, py = pt.x(), pt.y()
        r2 = radius * radius
        kept = []
        removed_any = False
        for item in self._items:
            if self._item_hits_point(item, px, py, r2):
                removed_any = True
            else:
                kept.append(item)
        if removed_any:
            # One drag of the eraser is one undo step.
            if not (self._dragging and self._erase_undo_pushed):
                self._push_undo()
                self._erase_undo_pushed = True
            self._items = kept
            if not self._dragging:
                self.items_changed.emit()
            self.update()

    @staticmethod
    def _item_hits_point(item: dict, px: float, py: float, r2: float) -> bool:
        t = item.get("type")
        if t in ("pen", "highlighter"):
            for x, y in item.get("points", []):
                if (x - px) ** 2 + (y - py) ** 2 <= r2:
                    return True
            return False
        if t in ("line", "rect", "ellipse", "arrow"):
            x1, y1, x2, y2 = item["x1"], item["y1"], item["x2"], item["y2"]
            rx0, rx1 = min(x1, x2) - 10, max(x1, x2) + 10
            ry0, ry1 = min(y1, y2) - 10, max(y1, y2) + 10
            return rx0 <= px <= rx1 and ry0 <= py <= ry1
        if t in ("text", "math"):
            ix, iy = item.get("x", 0), item.get("y", 0)
            return abs(px - ix) <= 60 and abs(py - iy) <= 28
        return False

    # ─── Rendering & Export ─────────────────────────────────────────────────

    def _resolve_color(self, raw: str, for_export: bool = False) -> QColor:
        if not raw or raw == "auto":
            if for_export:
                return QColor("#0F172A")
            return QColor("#F8FAFC" if ThemeManager.instance().is_dark else "#0F172A")
        return QColor(raw)

    def render_page(self, painter: QPainter, target_rect: QRectF, for_export: bool = False) -> None:
        is_dark = False if for_export else ThemeManager.instance().is_dark
        bg_col = QColor("#0D1117" if is_dark else "#FFFFFF")
        grid_col = QColor(255, 255, 255, 18) if is_dark else QColor(15, 23, 42, 22)
        painter.fillRect(target_rect, bg_col)

        # Paper background pattern
        step = 24
        if self._bg_style == "grid":
            painter.setPen(QPen(grid_col, 1))
            for x in range(int(target_rect.left()), int(target_rect.right()), step):
                painter.drawLine(x, int(target_rect.top()), x, int(target_rect.bottom()))
            for y in range(int(target_rect.top()), int(target_rect.bottom()), step):
                painter.drawLine(int(target_rect.left()), y, int(target_rect.right()), y)
        elif self._bg_style == "ruled":
            painter.setPen(QPen(grid_col, 1))
            for y in range(int(target_rect.top()) + 32, int(target_rect.bottom()), 28):
                painter.drawLine(int(target_rect.left()), y, int(target_rect.right()), y)
        elif self._bg_style == "dots":
            painter.setPen(QPen(grid_col, 2))
            for x in range(int(target_rect.left()) + 16, int(target_rect.right()), step):
                for y in range(int(target_rect.top()) + 16, int(target_rect.bottom()), step):
                    painter.drawPoint(x, y)

        items_to_draw = list(self._items)
        if self._active_draft is not None:
            items_to_draw.append(self._active_draft)

        for item in items_to_draw:
            t = item.get("type")
            col = self._resolve_color(item.get("color", "auto"), for_export=for_export)
            size = int(item.get("size", 3))

            if t in ("pen", "highlighter"):
                pts = item.get("points", [])
                if not pts:
                    continue
                if t == "highlighter":
                    col.setAlpha(95)
                pen = QPen(col, size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                if len(pts) == 1:
                    painter.drawPoint(QPointF(pts[0][0], pts[0][1]))
                else:
                    path = QPainterPath(QPointF(pts[0][0], pts[0][1]))
                    if len(pts) == 2:
                        path.lineTo(QPointF(pts[1][0], pts[1][1]))
                    else:
                        # Midpoint quadratic smoothing: hand-drawn strokes look like ink, not polylines.
                        for i in range(1, len(pts) - 1):
                            cx, cy = pts[i]
                            nx, ny = pts[i + 1]
                            path.quadTo(QPointF(cx, cy), QPointF((cx + nx) / 2.0, (cy + ny) / 2.0))
                        path.lineTo(QPointF(pts[-1][0], pts[-1][1]))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPath(path)

            elif t in ("line", "rect", "ellipse", "arrow"):
                painter.setPen(QPen(col, size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                x1, y1, x2, y2 = item["x1"], item["y1"], item["x2"], item["y2"]
                if t == "line":
                    painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
                elif t == "rect":
                    painter.drawRect(QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized())
                elif t == "ellipse":
                    painter.drawEllipse(QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized())
                elif t == "arrow":
                    painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
                    angle = math.atan2(y2 - y1, x2 - x1)
                    head_len = max(10.0, size * 3.5)
                    for delta in (2.6, -2.6):
                        hx = x2 + head_len * math.cos(angle + delta)
                        hy = y2 + head_len * math.sin(angle + delta)
                        painter.drawLine(QPointF(x2, y2), QPointF(hx, hy))

            elif t == "text":
                painter.setPen(col)
                font = QFont("Segoe UI", int(item.get("size", 14)))
                painter.setFont(font)
                painter.drawText(QRectF(item["x"], item["y"] - 10, 460, 260), Qt.TextFlag.TextWordWrap, item.get("text", ""))

            elif t == "math":
                expr = item.get("expr", "")
                pm = render_formula_pixmap(expr, color=col.name(), dpi=150)
                if pm is not None:
                    painter.drawPixmap(int(item["x"]), int(item["y"] - pm.height() / 2), pm)
                else:
                    painter.setPen(col)
                    painter.setFont(QFont("Consolas", 13))
                    painter.drawText(QPointF(item["x"], item["y"]), expr)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.render_page(painter, QRectF(self.rect()), for_export=False)
        if self._tool == "eraser" and self._hover_pt is not None:
            r = self.eraser_radius()
            painter.setBrush(QColor(148, 163, 184, 40))
            painter.setPen(QPen(QColor(148, 163, 184, 200), 1.2, Qt.PenStyle.DashLine))
            painter.drawEllipse(self._hover_pt, r, r)
        painter.end()

    def export_to_png(self, path: Path) -> None:
        img = QImage(self.size(), QImage.Format.Format_ARGB32)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.render_page(painter, QRectF(0, 0, self.width(), self.height()), for_export=True)
        painter.end()
        img.save(str(path), "PNG")

    def export_to_pdf(self, path: Path) -> None:
        writer = QPdfWriter(str(path))
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        painter = QPainter(writer)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        target = QRectF(0, 0, writer.width(), writer.height())
        scale_x = target.width() / max(1.0, float(self.width()))
        scale_y = target.height() / max(1.0, float(self.height()))
        s = min(scale_x, scale_y)
        painter.save()
        painter.scale(s, s)
        self.render_page(painter, QRectF(0, 0, self.width(), self.height()), for_export=True)
        painter.restore()
        painter.end()


class RoughNotebookWidget(QWidget):
    """Multi-page persistent Digital Rough Notebook linked to subject, topic, or question."""

    data_updated = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._current_page: Optional[StudyRoughPage] = None

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(500)
        self._autosave_timer.timeout.connect(self.save_current_page)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Pages Pane
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 8, 0)
        ll.setSpacing(8)

        p_hdr = QHBoxLayout()
        pages_lbl = QLabel("Pages")
        pages_lbl.setObjectName("sw_section_title")
        p_hdr.addWidget(pages_lbl)
        p_hdr.addStretch()
        new_btn = QPushButton("+ Page")
        new_btn.setObjectName("sw_primary_btn")
        new_btn.clicked.connect(lambda: self.create_new_page())
        p_hdr.addWidget(new_btn)
        ll.addLayout(p_hdr)

        self._pages_list = QListWidget()
        self._pages_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._pages_list.setMinimumWidth(130)
        self._pages_list.currentItemChanged.connect(self._on_page_selected)
        ll.addWidget(self._pages_list, 1)

        page_btns = QHBoxLayout()
        ren_btn = QPushButton("Rename")
        ren_btn.setObjectName("sw_secondary_btn")
        ren_btn.clicked.connect(self._rename_current_page)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("sw_danger_btn")
        del_btn.clicked.connect(self._delete_current_page)
        page_btns.addWidget(ren_btn)
        page_btns.addWidget(del_btn)
        ll.addLayout(page_btns)

        link_lbl = QLabel("LINKED TO")
        link_lbl.setObjectName("sw_label")
        ll.addWidget(link_lbl)
        self._topic_combo = QComboBox()
        self._topic_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._topic_combo.setMinimumWidth(100)
        self._topic_combo.currentIndexChanged.connect(self._save_page_metadata)
        ll.addWidget(self._topic_combo)

        self._question_combo = QComboBox()
        self._question_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._question_combo.setMinimumWidth(100)
        self._question_combo.currentIndexChanged.connect(self._save_page_metadata)
        ll.addWidget(self._question_combo)

        splitter.addWidget(left)

        # Right Canvas & Toolbar
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        rl.setSpacing(6)

        # One compact toolbar: tools | colours | sizes | paper | undo/redo/clear | export.
        bar = QFrame()
        bar.setObjectName("sw_toolbar")
        bar_l = QVBoxLayout(bar)
        bar_l.setContentsMargins(8, 6, 8, 6)
        tb = FlowLayout(hSpacing=4, vSpacing=6)
        self._tool_btns: dict[str, QToolButton] = {}
        for tid, icon, tip in [
            ("pen", "pen", "Pen (P)"),
            ("highlighter", "highlighter", "Marker (H)"),
            ("eraser", "eraser", "Eraser (E) — erases whole strokes"),
            ("line", "line", "Line (L)"),
            ("arrow", "arrow_right", "Arrow (A)"),
            ("rect", "square", "Rectangle (R)"),
            ("ellipse", "circle", "Circle (O)"),
            ("text", "type", "Text (T) — click where it goes"),
            ("math", "sigma", "Math / LaTeX (M)"),
        ]:
            b = self._tool_button(icon, tip, checkable=True)
            b.clicked.connect(lambda _c=False, tool=tid: self._select_tool(tool))
            self._tool_btns[tid] = b
            tb.addWidget(b)
        tb.addWidget(self._divider())

        self._color_swatches: dict[str, QToolButton] = {}
        text_col = ThemeManager.instance().color("text_main")
        for cname, cval in _PEN_COLORS:
            sw = QToolButton()
            sw.setObjectName("sw_swatch")
            sw.setCheckable(True)
            sw.setFixedSize(20, 20)
            sw.setToolTip(cname)
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            fill = text_col if cval == "auto" else cval
            sw.setStyleSheet(
                f"QToolButton#sw_swatch {{ background:{fill}; border-radius:10px; border:2px solid transparent; }}"
                f"QToolButton#sw_swatch:checked {{ border:2px solid {ThemeManager.instance().color('accent')}; }}"
            )
            sw.clicked.connect(lambda _c=False, v=cval: self._select_color(v))
            self._color_swatches[cval] = sw
            tb.addWidget(sw)
        tb.addWidget(self._divider())

        self._size_btns: dict[int, QToolButton] = {}
        for label, px in [("Fine", 2), ("Medium", 4), ("Bold", 7), ("Thick", 12)]:
            b = QToolButton()
            b.setObjectName("sw_icon_btn")
            b.setCheckable(True)
            b.setToolTip(f"{label} ({px}px)")
            b.setIcon(self._size_icon(px))
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(lambda _c=False, v=px: self._select_size(v))
            self._size_btns[px] = b
            tb.addWidget(b)
        tb.addWidget(self._divider())

        tb.addWidget(self._tool_button("undo", "Undo (Ctrl+Z)", self._canvas_undo))
        tb.addWidget(self._tool_button("redo", "Redo (Ctrl+Y)", self._canvas_redo))
        tb.addWidget(self._tool_button("trash", "Clear page", self._confirm_clear))
        tb.addWidget(self._divider())

        self._bg_combo = QComboBox()
        self._bg_combo.setToolTip("Paper")
        for lbl, val in [("Grid", "grid"), ("Ruled", "ruled"), ("Dots", "dots"), ("Blank", "blank")]:
            self._bg_combo.addItem(lbl, val)
        self._bg_combo.currentIndexChanged.connect(self._on_bg_changed)
        tb.addWidget(self._bg_combo)

        export_btn = self._tool_button("download", "Export page")
        export_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        em = QMenu(export_btn)
        em.addAction("Export as PNG image…", self._export_png)
        em.addAction("Export as PDF…", self._export_pdf)
        export_btn.setMenu(em)
        tb.addWidget(export_btn)
        bar_l.addLayout(tb)
        rl.addWidget(bar)

        # Legacy combos kept (hidden) for callers that set size/colour through them.
        self._size_combo = QComboBox()
        for label, px in [("Fine (2px)", 2), ("Medium (4px)", 4), ("Bold (7px)", 7), ("Thick (12px)", 12)]:
            self._size_combo.addItem(label, px)
        self._size_combo.setCurrentIndex(1)
        self._size_combo.currentIndexChanged.connect(lambda _: self._select_size(int(self._size_combo.currentData() or 4)))
        self._color_combo = QComboBox()
        for cname, cval in _PEN_COLORS:
            self._color_combo.addItem(cname, cval)
        self._color_combo.currentIndexChanged.connect(lambda _: self._select_color(str(self._color_combo.currentData() or "auto")))

        scroll = QScrollArea()
        scroll.setObjectName("sw_reader_desk")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(False)
        scroll.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._canvas = RoughCanvasWidget()
        self._canvas.items_changed.connect(self._on_canvas_changed)
        scroll.setWidget(self._canvas)
        self._scroll = scroll
        scroll.viewport().installEventFilter(self)
        rl.addWidget(scroll, 1)

        self._status_lbl = QLabel("Ready — drawings save automatically")
        self._status_lbl.setObjectName("sw_hint")
        rl.addWidget(self._status_lbl)

        splitter.addWidget(right)
        splitter.setSizes([170, 900])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        self._select_tool("pen")
        self._select_color("auto")
        self._select_size(4)
        self._install_shortcuts()

    # ─── Toolbar helpers ────────────────────────────────────────────────────

    def _tool_button(self, icon: str, tip: str, slot=None, checkable: bool = False) -> QToolButton:
        b = QToolButton()
        b.setObjectName("sw_icon_btn")
        b.setIcon(get_icon(icon, "text_sub", 18))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.setCheckable(checkable)
        b.setAutoRaise(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if slot is not None:
            b.clicked.connect(lambda _c=False: slot())
        return b

    @staticmethod
    def _divider() -> QFrame:
        d = QFrame()
        d.setObjectName("sw_vdivider")
        d.setFixedSize(1, 22)
        return d

    @staticmethod
    def _size_icon(px: int):
        pm = QPixmap(18, 18)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ThemeManager.instance().color("text_sub", "#94A3B8")))
        d = min(16.0, 3.0 + px * 1.1)
        p.drawEllipse(QRectF(9 - d / 2, 9 - d / 2, d, d))
        p.end()
        return QIcon(pm)

    def _select_color(self, value: str) -> None:
        self._canvas.set_color(value)
        for v, sw in self._color_swatches.items():
            sw.setChecked(v == value)

    def _select_size(self, px: int) -> None:
        self._canvas.set_pen_size(px)
        for v, b in self._size_btns.items():
            b.setChecked(v == px)

    def _install_shortcuts(self) -> None:
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        keymap = {"P": "pen", "H": "highlighter", "E": "eraser", "L": "line", "A": "arrow",
                  "R": "rect", "O": "ellipse", "T": "text", "M": "math"}
        for key, tool in keymap.items():
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(ctx)
            sc.activated.connect(lambda t=tool: self._select_tool(t))
        for seq, fn in ((QKeySequence.StandardKey.Undo, self._canvas_undo),
                        (QKeySequence.StandardKey.Redo, self._canvas_redo),
                        ("Ctrl+Y", self._canvas_redo)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(ctx)
            sc.activated.connect(fn)

    def _confirm_clear(self) -> None:
        if not self._canvas.export_items():
            return
        ans = QMessageBox.question(
            self, "Clear page?", "Erase everything on this page? (You can still Undo.)",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._canvas_clear()

    def eventFilter(self, obj, event) -> bool:
        if hasattr(self, "_scroll") and obj is self._scroll.viewport() and event.type() == QEvent.Type.Resize:
            vp = self._scroll.viewport().size()
            self._canvas.fit_to_viewport(vp.width(), vp.height())
        return super().eventFilter(obj, event)

    def _select_tool(self, tool: str) -> None:
        self._canvas.set_tool(tool)
        for tid, btn in self._tool_btns.items():
            btn.setChecked(tid == tool)

    def set_subject(self, subject_id: Optional[int], question_id: Optional[int] = None) -> None:
        if self._autosave_timer.isActive():
            self.save_current_page()
        self._subject_id = subject_id
        self._current_page = None
        self._refresh_meta_combos()
        self.reload_pages(for_question_id=question_id)

    def _refresh_meta_combos(self) -> None:
        topics = self._repo.get_study_topics(self._subject_id) if self._subject_id else []
        questions = self._repo.get_study_questions(self._subject_id) if self._subject_id else []

        self._topic_combo.blockSignals(True)
        self._topic_combo.clear()
        self._topic_combo.addItem("No Topic", None)
        for t in topics:
            self._topic_combo.addItem(t.name, t.id)
        self._topic_combo.blockSignals(False)

        self._question_combo.blockSignals(True)
        self._question_combo.clear()
        self._question_combo.addItem("Not Linked to Question", None)
        for q in questions:
            num = f"{q.question_number} · " if q.question_number else ""
            self._question_combo.addItem(f"{num}{q.title or q.statement[:40]}", q.id)
        self._question_combo.blockSignals(False)

    def reload_pages(
        self, select_page_id: Optional[int] = None, for_question_id: Optional[int] = None
    ) -> None:
        self._pages_list.blockSignals(True)
        self._pages_list.clear()
        if self._subject_id is None:
            self._pages_list.blockSignals(False)
            return

        pages = self._repo.get_rough_pages(self._subject_id)
        if not pages:
            # Auto-create first blank page for frictionless instant sketching
            first = StudyRoughPage(
                subject_id=self._subject_id,
                question_id=for_question_id,
                title="Page 1",
                background_style="grid",
            )
            self._repo.save_rough_page(first)
            pages = self._repo.get_rough_pages(self._subject_id)

        if for_question_id is not None:
            matched = next((p for p in pages if p.question_id == for_question_id), None)
            if matched is None:
                q_page = StudyRoughPage(
                    subject_id=self._subject_id,
                    question_id=for_question_id,
                    title=f"Rough Work (Q#{for_question_id})",
                    background_style="grid",
                )
                select_page_id = self._repo.save_rough_page(q_page)
                pages = self._repo.get_rough_pages(self._subject_id)
            else:
                select_page_id = matched.id

        target_id = select_page_id or (self._current_page.id if self._current_page else None)
        sel_row = 0 if pages else -1
        for i, p in enumerate(pages):
            item = QListWidgetItem(p.title)
            item.setData(Qt.ItemDataRole.UserRole, p.id)
            self._pages_list.addItem(item)
            if target_id is not None and p.id == target_id:
                sel_row = i
        self._pages_list.blockSignals(False)

        if sel_row >= 0:
            self._pages_list.setCurrentRow(sel_row)
            pid = int(self._pages_list.item(sel_row).data(Qt.ItemDataRole.UserRole))
            self._load_page(pid)

    def _on_page_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        if self._autosave_timer.isActive():
            self.save_current_page()
        if item is not None:
            pid = item.data(Qt.ItemDataRole.UserRole)
            if pid is not None:
                self._load_page(int(pid))

    def _load_page(self, page_id: int) -> None:
        p = self._repo.get_rough_page(page_id)
        if p is None:
            return
        self._current_page = p
        try:
            items = json.loads(p.strokes_json or "[]")
        except Exception:
            items = []
        self._canvas.load_items(items, background_style=p.background_style)

        self._bg_combo.blockSignals(True)
        self._bg_combo.setCurrentIndex(max(0, self._bg_combo.findData(p.background_style)))
        self._bg_combo.blockSignals(False)

        self._topic_combo.blockSignals(True)
        self._topic_combo.setCurrentIndex(max(0, self._topic_combo.findData(p.topic_id)))
        self._topic_combo.blockSignals(False)

        self._question_combo.blockSignals(True)
        self._question_combo.setCurrentIndex(max(0, self._question_combo.findData(p.question_id)))
        self._question_combo.blockSignals(False)
        self._status_lbl.setText(f"Loaded '{p.title}'")

    def create_new_page(self, title: Optional[str] = None, question_id: Optional[int] = None) -> Optional[StudyRoughPage]:
        if self._subject_id is None:
            return None
        if self._autosave_timer.isActive():
            self.save_current_page()
        existing = self._repo.get_rough_pages(self._subject_id)
        page = StudyRoughPage(
            subject_id=self._subject_id,
            topic_id=self._topic_combo.currentData(),
            question_id=question_id if question_id is not None else self._question_combo.currentData(),
            title=title or f"Page {len(existing) + 1}",
            background_style=str(self._bg_combo.currentData() or "grid"),
        )
        pid = self._repo.save_rough_page(page)
        self.reload_pages(select_page_id=pid)
        self.data_updated.emit()
        return page

    def _rename_current_page(self) -> None:
        if self._current_page is None:
            return
        txt, ok = QInputDialog.getText(self, "Rename Page", "Page title:", text=self._current_page.title)
        if ok and txt.strip():
            self._current_page.title = txt.strip()
            self._repo.save_rough_page(self._current_page)
            self.reload_pages(select_page_id=self._current_page.id)

    def _delete_current_page(self) -> None:
        if self._current_page is None or self._current_page.id is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete Rough Page?",
            f"Delete '{self._current_page.title}'?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            pid = self._current_page.id
            self._autosave_timer.stop()
            self._current_page = None
            self._repo.delete_rough_page(pid)
            self.reload_pages()
            self.data_updated.emit()

    def _save_page_metadata(self) -> None:
        if self._current_page is None:
            return
        self._current_page.topic_id = self._topic_combo.currentData()
        self._current_page.question_id = self._question_combo.currentData()
        self._repo.save_rough_page(self._current_page)

    def _on_bg_changed(self) -> None:
        bg = str(self._bg_combo.currentData() or "grid")
        self._canvas.set_background_style(bg)
        if self._current_page is not None:
            self._current_page.background_style = bg
            self._autosave_timer.start()

    def _on_canvas_changed(self) -> None:
        self._status_lbl.setText("Saving...")
        self._autosave_timer.start()

    def save_current_page(self) -> None:
        self._autosave_timer.stop()
        if self._current_page is None:
            return
        self._current_page.strokes_json = json.dumps(self._canvas.export_items())
        self._current_page.background_style = str(self._bg_combo.currentData() or "grid")
        self._repo.save_rough_page(self._current_page)
        self._status_lbl.setText("All strokes saved automatically")

    def _canvas_undo(self) -> None:
        self._canvas.undo()

    def _canvas_redo(self) -> None:
        self._canvas.redo()

    def _canvas_clear(self) -> None:
        self._canvas.clear_page()

    def _export_png(self) -> None:
        if self._current_page is None:
            return
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Export Page as Image", f"{self._current_page.title}.png", "PNG Image (*.png)"
        )
        if save_path:
            self._canvas.export_to_png(Path(save_path))
            self._status_lbl.setText(f"Exported PNG: {Path(save_path).name}")

    def _export_pdf(self) -> None:
        if self._current_page is None:
            return
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Export Page as PDF", f"{self._current_page.title}.pdf", "PDF Document (*.pdf)"
        )
        if save_path:
            self._canvas.export_to_pdf(Path(save_path))
            self._status_lbl.setText(f"Exported PDF: {Path(save_path).name}")

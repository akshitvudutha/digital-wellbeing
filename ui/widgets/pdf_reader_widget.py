"""Interactive study PDF Reader: crisp paper rendering, zoom, search, highlights, bookmarks,
notes, question creation and automatic question detection."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QIODevice,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtPdf import QPdfDocument, QPdfSearchModel
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyDocument, StudyPdfAnnotation
from database.repository import Repository
from ui.icons import get_icon
from ui.theme import ThemeManager
from ui.widgets.flow_layout import FlowLayout
from utils.question_extractor import DetectedQuestion, extract_questions


_HIGHLIGHT_COLORS = [
    ("Amber", "#F59E0B"),
    ("Emerald", "#10B981"),
    ("Sky", "#38BDF8"),
    ("Rose", "#F43F5E"),
]

# Logical pixels per PDF point at 100% zoom (a 595pt A4 page is ~744px wide).
_PT_SCALE = 1.25
_MIN_ZOOM = 0.4
_MAX_ZOOM = 4.0
_PAGE_MARGIN = 18


class _PdfPageCanvas(QWidget):
    """Page surface: white paper, crisp bitmap, saved highlights, search hits & text selection."""

    selection_changed = Signal(str, list)  # text, normalized_rects [[x0,y0,x1,y1], ...]
    create_question_requested = Signal(str)
    highlight_requested = Signal(str, list)
    bookmark_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self._page_image: Optional[QImage] = None
        self._page_pt_size = QSize(595, 842)
        self._doc: Optional[QPdfDocument] = None
        self._page_index = 0
        self._zoom = 1.0
        self._invert = False

        self._saved_highlights: List[StudyPdfAnnotation] = []
        self._search_rects: List[QRectF] = []
        self._selection_rects_pt: List[QRectF] = []
        self._selection_text = ""

        self._dragging = False
        self._drag_start_pt: Optional[QPointF] = None

    def set_render_state(
        self,
        doc: Optional[QPdfDocument],
        page_index: int,
        zoom: float,
        image: Optional[QImage],
        page_pt_size,
        highlights: List[StudyPdfAnnotation],
        search_rects: List[QRectF],
        invert: bool = False,
    ) -> None:
        self._doc = doc
        self._page_index = page_index
        self._zoom = max(0.25, zoom)
        self._page_image = image
        self._page_pt_size = page_pt_size
        self._saved_highlights = highlights
        self._search_rects = search_rects
        self._selection_rects_pt = []
        self._selection_text = ""
        self._invert = invert

        if image is not None and not image.isNull():
            scale = self._point_to_widget_scale()
            w = max(120, int(round(self._page_pt_size.width() * scale)))
            h = max(160, int(round(self._page_pt_size.height() * scale)))
            self.setFixedSize(w, h)
        else:
            self.setFixedSize(620, 400)
        self.update()

    def _point_to_widget_scale(self) -> float:
        return self._zoom * _PT_SCALE

    def _widget_to_point(self, pos: QPoint) -> QPointF:
        scale = self._point_to_widget_scale()
        return QPointF(pos.x() / scale, pos.y() / scale)

    def _normalized_from_pt_rects(self, pt_rects: List[QRectF]) -> list[list[float]]:
        pw = max(1.0, float(self._page_pt_size.width()))
        ph = max(1.0, float(self._page_pt_size.height()))
        return [
            [round(r.left() / pw, 5), round(r.top() / ph, 5), round(r.right() / pw, 5), round(r.bottom() / ph, 5)]
            for r in pt_rects
        ]

    def get_current_selection(self) -> tuple[str, list[list[float]]]:
        return self._selection_text, self._normalized_from_pt_rects(self._selection_rects_pt)

    def clear_selection(self) -> None:
        self._selection_rects_pt = []
        self._selection_text = ""
        self.selection_changed.emit("", [])
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._doc is not None:
            self._dragging = True
            self._drag_start_pt = self._widget_to_point(event.position().toPoint())
            self.clear_selection()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and self._doc is not None and self._drag_start_pt is not None:
            self._update_selection(self._drag_start_pt, self._widget_to_point(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self._doc is not None and self._drag_start_pt is not None:
                self._update_selection(self._drag_start_pt, self._widget_to_point(event.position().toPoint()))
        super().mouseReleaseEvent(event)

    def _update_selection(self, p1: QPointF, p2: QPointF) -> None:
        if self._doc is None or self._doc.status() != QPdfDocument.Status.Ready:
            return
        try:
            sel = self._doc.getSelection(self._page_index, p1, p2)
            self._selection_text = sel.text().strip()
            self._selection_rects_pt = [poly.boundingRect() for poly in sel.bounds()]
            self.selection_changed.emit(self._selection_text, self._normalized_from_pt_rects(self._selection_rects_pt))
            self.update()
        except Exception:
            pass

    def contextMenuEvent(self, event) -> None:
        if self._doc is None:
            return
        menu = QMenu(self)
        if self._selection_text:
            act_q = QAction("Add as question", menu)
            act_q.triggered.connect(lambda: self.create_question_requested.emit(self._selection_text))
            menu.addAction(act_q)

            act_hl = QAction("Highlight", menu)
            act_hl.triggered.connect(
                lambda: self.highlight_requested.emit(
                    self._selection_text, self._normalized_from_pt_rects(self._selection_rects_pt)
                )
            )
            menu.addAction(act_hl)

            act_copy = QAction("Copy text", menu)
            act_copy.triggered.connect(lambda: QApplication.clipboard().setText(self._selection_text))
            menu.addAction(act_copy)
            menu.addSeparator()

        act_bm = QAction("Bookmark this page", menu)
        act_bm.triggered.connect(self.bookmark_requested.emit)
        menu.addAction(act_bm)
        menu.exec(event.globalPos())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._page_image is None or self._page_image.isNull():
            return

        # PDF pages are transparent where nothing is drawn. Always lay down paper
        # first, otherwise black text lands on the dark app background.
        paper = QColor("#1E1E1E") if self._invert else QColor("#FFFFFF")
        painter.fillRect(self.rect(), paper)
        painter.drawImage(QRectF(self.rect()), self._page_image)

        w = float(self.width())
        h = float(self.height())
        scale = self._point_to_widget_scale()

        for ann in self._saved_highlights:
            try:
                rects = json.loads(ann.rects_json or "[]")
            except Exception:
                rects = []
            col = QColor(ann.color or "#F59E0B")
            col.setAlpha(80)
            painter.setBrush(col)
            painter.setPen(Qt.PenStyle.NoPen)
            for item in rects:
                if len(item) == 4:
                    x0, y0, x1, y1 = item
                    painter.drawRoundedRect(
                        QRectF(x0 * w, y0 * h, max(4.0, (x1 - x0) * w), max(4.0, (y1 - y0) * h)), 2, 2
                    )

        if self._search_rects:
            painter.setBrush(QColor(250, 204, 21, 90))
            painter.setPen(QPen(QColor(234, 179, 8, 220), 1.2))
            for r in self._search_rects:
                painter.drawRoundedRect(QRectF(r.x() * scale, r.y() * scale, r.width() * scale, r.height() * scale), 2, 2)

        if self._selection_rects_pt:
            painter.setBrush(QColor(59, 130, 246, 70))
            painter.setPen(Qt.PenStyle.NoPen)
            for r in self._selection_rects_pt:
                painter.drawRect(QRectF(r.x() * scale, r.y() * scale, r.width() * scale, r.height() * scale))


class _PageDesk(QWidget):
    """Neutral 'desk' behind the page that draws a soft shadow around it."""

    def __init__(self, canvas: _PdfPageCanvas, parent=None) -> None:
        super().__init__(parent)
        self._canvas = canvas
        lay = QVBoxLayout(self)
        lay.setContentsMargins(_PAGE_MARGIN, _PAGE_MARGIN, _PAGE_MARGIN, _PAGE_MARGIN)
        lay.addWidget(canvas, 0, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

    def paintEvent(self, event) -> None:
        if not self._canvas.isVisible():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        geo = QRectF(self._canvas.geometry())
        for i, alpha in enumerate((28, 18, 10, 5)):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(geo.adjusted(-i - 1, -i, i + 1, i + 2), 3 + i, 3 + i)


class PdfReaderWidget(QWidget):
    """Full PDF viewer with upload, navigation, zoom, search, highlights, bookmarks and question tools."""

    create_question_from_selection = Signal(str, int, int)  # text, document_id, page_number (1-based)
    document_changed = Signal(object)  # StudyDocument or None
    review_detected_questions_requested = Signal(int, list)  # document_id, [DetectedQuestion]

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._docs: List[StudyDocument] = []
        self._current_doc: Optional[StudyDocument] = None

        self._pdf_doc = QPdfDocument(self)
        self._pdf_buffer: Optional[QBuffer] = None
        self._pdf_bytes: Optional[QByteArray] = None
        self._search_model = QPdfSearchModel(self)
        self._search_model.setDocument(self._pdf_doc)

        self._current_page = 1  # 1-based
        self._zoom = 1.0
        self._fit_mode = True  # keep the page fitted to the viewport width while resizing
        self._invert = False
        self._highlight_color = _HIGHLIGHT_COLORS[0][1]
        self._match_pages: List[int] = []  # 1-based pages matching current search
        self._match_cursor = -1
        self._last_query = ""
        self._detected: List[DetectedQuestion] = []
        self._wheel_flip_armed = False

        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(60)
        self._refit_timer.timeout.connect(self._refit_if_needed)

        self._build_ui()
        self._install_shortcuts()

    # ─── UI ──────────────────────────────────────────────────────────────────

    def _icon_btn(self, icon: str, tip: str, slot=None, checkable: bool = False) -> QToolButton:
        b = QToolButton()
        b.setObjectName("sw_icon_btn")
        b.setIcon(get_icon(icon, "text_sub", 18))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setCheckable(checkable)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if slot is not None:
            b.clicked.connect(slot)
        return b

    @staticmethod
    def _divider() -> QFrame:
        d = QFrame()
        d.setObjectName("sw_vdivider")
        d.setFixedSize(1, 22)
        return d

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # ── Toolbar: one surface, wraps on narrow windows ────────────────────
        bar = QFrame()
        bar.setObjectName("sw_toolbar")
        bar_l = QVBoxLayout(bar)
        bar_l.setContentsMargins(8, 6, 8, 6)
        bar_l.setSpacing(0)
        flow = FlowLayout(hSpacing=6, vSpacing=6)

        self._doc_combo = QComboBox()
        self._doc_combo.setMinimumWidth(160)
        self._doc_combo.setMaximumWidth(320)
        self._doc_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._doc_combo.setMinimumContentsLength(18)
        self._doc_combo.setToolTip("Switch document")
        self._doc_combo.currentIndexChanged.connect(self._on_doc_combo_changed)
        flow.addWidget(self._doc_combo)
        flow.addWidget(self._divider())

        self._prev_btn = self._icon_btn("chevron_left", "Previous page (PgUp)", lambda: self.go_to_page(self._current_page - 1))
        flow.addWidget(self._prev_btn)
        self._page_spin = QSpinBox()
        self._page_spin.setObjectName("sw_page_spin")
        self._page_spin.setMinimum(1)
        self._page_spin.setMaximum(1)
        self._page_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._page_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._page_spin.setFixedWidth(52)
        self._page_spin.setKeyboardTracking(False)
        self._page_spin.valueChanged.connect(self._on_page_spin_changed)
        flow.addWidget(self._page_spin)
        self._page_total_lbl = QLabel("/ 0")
        self._page_total_lbl.setObjectName("sw_hint")
        self._page_total_lbl.setFixedHeight(32)
        self._page_total_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        flow.addWidget(self._page_total_lbl)
        self._next_btn = self._icon_btn("chevron_right", "Next page (PgDn)", lambda: self.go_to_page(self._current_page + 1))
        flow.addWidget(self._next_btn)
        flow.addWidget(self._divider())

        flow.addWidget(self._icon_btn("zoom_out", "Zoom out (Ctrl −)", lambda: self.set_zoom(self._zoom - 0.1)))
        self._zoom_lbl = QPushButton("100%")
        self._zoom_lbl.setObjectName("sw_zoom_btn")
        self._zoom_lbl.setToolTip("Zoom presets")
        self._zoom_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self._zoom_lbl.clicked.connect(self._show_zoom_menu)
        flow.addWidget(self._zoom_lbl)
        flow.addWidget(self._icon_btn("zoom_in", "Zoom in (Ctrl +)", lambda: self.set_zoom(self._zoom + 0.1)))
        self._fit_btn = self._icon_btn("fit_width", "Fit to width (Ctrl 0)", lambda: self.fit_width(), checkable=True)
        flow.addWidget(self._fit_btn)
        flow.addWidget(self._divider())

        self._search_edit = QLineEdit()
        self._search_edit.setObjectName("sw_search")
        self._search_edit.setPlaceholderText("Search in PDF  (Ctrl F)")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.addAction(get_icon("search", "text_sub", 16), QLineEdit.ActionPosition.LeadingPosition)
        self._search_edit.setMinimumWidth(180)
        self._search_edit.setMaximumWidth(260)
        self._search_edit.returnPressed.connect(lambda: self.search_text())
        self._search_edit.textChanged.connect(self._on_search_text_edited)
        flow.addWidget(self._search_edit)
        flow.addWidget(self._icon_btn("chevron_up", "Previous match (Shift Enter)", lambda: self.search_previous()))
        flow.addWidget(self._icon_btn("chevron_down", "Next match (Enter)", lambda: self.search_text()))
        self._search_status = QLabel("")
        self._search_status.setObjectName("sw_hint")
        self._search_status.setFixedHeight(32)
        self._search_status.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        flow.addWidget(self._search_status)
        flow.addWidget(self._divider())

        # Highlight colour swatches + annotation tools
        self._swatches: list[QToolButton] = []
        for cname, cval in _HIGHLIGHT_COLORS:
            sw = QToolButton()
            sw.setObjectName("sw_swatch")
            sw.setCheckable(True)
            sw.setFixedSize(20, 20)
            sw.setToolTip(f"Highlight colour: {cname}")
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.setStyleSheet(
                f"QToolButton#sw_swatch {{ background:{cval}; border-radius:10px; border:2px solid transparent; }}"
                f"QToolButton#sw_swatch:checked {{ border:2px solid {ThemeManager.instance().color('text_main')}; }}"
            )
            sw.clicked.connect(lambda _c=False, v=cval: self._set_highlight_color(v))
            self._swatches.append(sw)
            flow.addWidget(sw)
        self._swatches[0].setChecked(True)
        # Kept for compatibility with older callers/tests that read the combo.
        self._hl_color_combo = QComboBox()
        for cname, cval in _HIGHLIGHT_COLORS:
            self._hl_color_combo.addItem(cname, cval)
        self._hl_color_combo.setVisible(False)

        self._hl_btn = self._icon_btn("highlighter", "Highlight selected text", self._highlight_current_selection)
        flow.addWidget(self._hl_btn)
        flow.addWidget(self._icon_btn("bookmark", "Bookmark this page", self.add_bookmark_on_current_page))
        flow.addWidget(self._icon_btn("note", "Add a note to this page", self.add_note_on_current_page))
        self._ann_toggle = self._icon_btn("list", "Show bookmarks, highlights & notes", self._toggle_annotations, checkable=True)
        flow.addWidget(self._ann_toggle)
        flow.addWidget(self._divider())

        self._make_q_btn = QPushButton("Add as question")
        self._make_q_btn.setObjectName("sw_secondary_btn")
        self._make_q_btn.setIcon(get_icon("plus", "text_main", 14))
        self._make_q_btn.setToolTip("Select question text on the page, then click to save it as a question")
        self._make_q_btn.clicked.connect(self._emit_create_question_from_selection)
        flow.addWidget(self._make_q_btn)

        self._detect_btn = QPushButton("Detect questions")
        self._detect_btn.setObjectName("sw_primary_btn")
        self._detect_btn.setIcon(get_icon("wand", "#FFFFFF", 15))
        self._detect_btn.setToolTip("Scan this PDF for numbered questions and import them")
        self._detect_btn.clicked.connect(self.detect_questions)
        flow.addWidget(self._detect_btn)

        self._more_btn = self._icon_btn("more", "More")
        self._more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more = QMenu(self._more_btn)
        more.addAction(get_icon("upload", "text_main", 16), "Upload PDF…", self._prompt_upload_pdf)
        self._invert_action = more.addAction(get_icon("moon", "text_main", 16), "Dark page (night reading)")
        self._invert_action.setCheckable(True)
        self._invert_action.toggled.connect(self._set_invert)
        more.addSeparator()
        more.addAction(get_icon("trash", "danger_text", 16), "Remove this PDF…", self._remove_current_pdf)
        self._more_btn.setMenu(more)
        flow.addWidget(self._more_btn)

        bar_l.addLayout(flow)
        root.addWidget(bar)
        # Legacy handles some callers still poke at.
        self._remove_pdf_btn = QPushButton()
        self._remove_pdf_btn.setVisible(False)
        self._remove_pdf_btn.clicked.connect(self._remove_current_pdf)

        # ── Detected-questions banner ───────────────────────────────────────
        self._detect_banner = QFrame()
        self._detect_banner.setObjectName("sw_banner_card")
        dbl = QHBoxLayout(self._detect_banner)
        dbl.setContentsMargins(12, 8, 8, 8)
        dbl.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon("sparkles", "accent", 18).pixmap(18, 18))
        dbl.addWidget(icon_lbl)
        self._detect_lbl = QLabel("")
        self._detect_lbl.setWordWrap(True)
        self._detect_lbl.setObjectName("sw_banner_text")
        dbl.addWidget(self._detect_lbl, 1)
        review_btn = QPushButton("Review && import")
        review_btn.setObjectName("sw_primary_btn")
        review_btn.clicked.connect(self._emit_review_detected)
        dbl.addWidget(review_btn)
        close_btn = self._icon_btn("close", "Dismiss", lambda: self._detect_banner.setVisible(False))
        dbl.addWidget(close_btn)
        self._detect_banner.setVisible(False)
        root.addWidget(self._detect_banner)

        # ── Page area + annotations drawer ──────────────────────────────────
        body = QHBoxLayout()
        body.setSpacing(8)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("sw_reader_desk")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._canvas = _PdfPageCanvas()
        self._canvas.highlight_requested.connect(self._save_highlight_from_canvas)
        self._canvas.create_question_requested.connect(self._emit_create_question_text)
        self._canvas.bookmark_requested.connect(self.add_bookmark_on_current_page)
        self._canvas.selection_changed.connect(self._on_selection_changed)
        self._desk = _PageDesk(self._canvas)
        self._desk.setObjectName("sw_reader_desk_inner")
        self._scroll.setWidget(self._desk)
        self._scroll.viewport().installEventFilter(self)

        # Empty state shown when the subject has no PDFs yet
        self._empty = QFrame()
        self._empty.setObjectName("sw_empty_state")
        el = QVBoxLayout(self._empty)
        el.setContentsMargins(24, 40, 24, 40)
        el.setSpacing(10)
        el.addStretch()
        e_icon = QLabel()
        e_icon.setPixmap(get_icon("pdf", "text_sub", 44).pixmap(44, 44))
        e_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(e_icon)
        e_title = QLabel("No PDF open")
        e_title.setObjectName("sw_section_title")
        e_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(e_title)
        e_hint = QLabel(
            "Upload a question bank, lab manual or lecture notes. Notch finds the numbered "
            "questions for you so you can solve them one by one."
        )
        e_hint.setObjectName("sw_hint")
        e_hint.setWordWrap(True)
        e_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_hint.setMaximumWidth(420)
        el.addWidget(e_hint, 0, Qt.AlignmentFlag.AlignHCenter)
        e_btn = QPushButton("Upload PDF")
        e_btn.setObjectName("sw_primary_btn")
        e_btn.setIcon(get_icon("upload", "#FFFFFF", 15))
        e_btn.clicked.connect(self._prompt_upload_pdf)
        el.addWidget(e_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        el.addStretch()

        page_col = QVBoxLayout()
        page_col.setSpacing(0)
        page_col.addWidget(self._scroll, 1)
        page_col.addWidget(self._empty, 1)
        body.addLayout(page_col, 1)

        self._drawer = QFrame()
        self._drawer.setObjectName("sw_inner_card")
        self._drawer.setFixedWidth(260)
        dl = QVBoxLayout(self._drawer)
        dl.setContentsMargins(10, 10, 10, 10)
        dl.setSpacing(6)
        dl_hdr = QHBoxLayout()
        dl_title = QLabel("Annotations")
        dl_title.setObjectName("sw_section_title")
        dl_hdr.addWidget(dl_title, 1)
        del_ann_btn = self._icon_btn("trash", "Delete selected annotation", self._delete_selected_annotation)
        dl_hdr.addWidget(del_ann_btn)
        dl.addLayout(dl_hdr)
        self._ann_list = QListWidget()
        self._ann_list.setWordWrap(True)
        self._ann_list.itemClicked.connect(self._on_annotation_clicked)
        dl.addWidget(self._ann_list, 1)
        self._ann_empty = QLabel("Bookmarks, highlights and page notes appear here. Click one to jump to its page.")
        self._ann_empty.setObjectName("sw_hint")
        self._ann_empty.setWordWrap(True)
        dl.addWidget(self._ann_empty)
        self._drawer.setVisible(False)
        body.addWidget(self._drawer)

        root.addLayout(body, 1)
        self._sync_empty_state()

    def _install_shortcuts(self) -> None:
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for seq, fn in (
            (QKeySequence.StandardKey.Find, lambda: (self._search_edit.setFocus(), self._search_edit.selectAll())),
            (QKeySequence.StandardKey.ZoomIn, lambda: self.set_zoom(self._zoom + 0.1)),
            ("Ctrl+=", lambda: self.set_zoom(self._zoom + 0.1)),
            (QKeySequence.StandardKey.ZoomOut, lambda: self.set_zoom(self._zoom - 0.1)),
            ("Ctrl+0", self.fit_width),
            ("PgDown", lambda: self.go_to_page(self._current_page + 1)),
            ("PgUp", lambda: self.go_to_page(self._current_page - 1)),
            ("Home", lambda: self.go_to_page(1)),
            ("End", lambda: self.go_to_page(self._pdf_doc.pageCount())),
            ("Shift+Return", self.search_previous),
        ):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(ctx)
            sc.activated.connect(fn)

    def _sync_empty_state(self) -> None:
        has_doc = self._current_doc is not None
        self._scroll.setVisible(has_doc)
        self._empty.setVisible(not has_doc)
        self._doc_combo.setVisible(bool(self._docs))
        for w in (self._detect_btn, self._make_q_btn):
            w.setEnabled(has_doc)

    # ─── Document Lifecycle ──────────────────────────────────────────────────

    def set_subject(self, subject_id: Optional[int], select_doc_id: Optional[int] = None) -> None:
        self._subject_id = subject_id
        self._detect_banner.setVisible(False)
        self.reload_documents(select_doc_id=select_doc_id)

    def reload_documents(self, select_doc_id: Optional[int] = None) -> None:
        if self._subject_id is None:
            self._docs = []
        else:
            self._docs = self._repo.get_study_documents(self._subject_id)

        target_id = select_doc_id or (self._current_doc.id if self._current_doc else None)
        self._doc_combo.blockSignals(True)
        self._doc_combo.clear()
        for doc in self._docs:
            pages_txt = f"{doc.page_count} page{'s' if doc.page_count != 1 else ''}"
            label = f"{doc.title}  ·  {pages_txt}" if doc.page_count else doc.title
            self._doc_combo.addItem(get_icon("pdf", "text_sub", 16), label, doc.id)
        self._doc_combo.blockSignals(False)

        if self._docs:
            idx = max(0, self._doc_combo.findData(target_id))
            self._doc_combo.setCurrentIndex(idx)
            self._load_document_by_id(int(self._doc_combo.currentData()))
        else:
            self._close_pdf_doc()
            self._current_doc = None
            self._page_total_lbl.setText("/ 0")
            self._page_spin.setMaximum(1)
            self._canvas.set_render_state(None, 0, 1.0, None, QSize(595, 842), [], [])
            self._ann_list.clear()
            self._detect_banner.setVisible(False)
            self._sync_empty_state()
            self.document_changed.emit(None)

    def _close_pdf_doc(self) -> None:
        try:
            self._pdf_doc.close()
        except Exception:
            pass
        if self._pdf_buffer is not None:
            try:
                self._pdf_buffer.close()
            except Exception:
                pass
            self._pdf_buffer = None
        self._pdf_bytes = None

    def _on_doc_combo_changed(self, _index: int) -> None:
        doc_id = self._doc_combo.currentData()
        if doc_id is not None:
            self._detect_banner.setVisible(False)
            self._load_document_by_id(int(doc_id))

    def _load_document_by_id(self, document_id: int) -> None:
        doc = self._repo.get_study_document(document_id)
        if doc is None:
            return
        self._current_doc = doc
        self._close_pdf_doc()

        try:
            pdf_path = self._repo.study_storage.resolve(doc.stored_rel_path)
            raw = pdf_path.read_bytes()
        except Exception as exc:
            QMessageBox.warning(self, "PDF missing", f"Could not open stored PDF: {exc}")
            return

        # Load from an in-memory QBuffer so Windows never holds a file handle lock.
        self._pdf_bytes = QByteArray(raw)
        self._pdf_buffer = QBuffer(self._pdf_bytes, self)
        self._pdf_buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._pdf_doc.load(self._pdf_buffer)

        pages = max(1, self._pdf_doc.pageCount())
        if doc.page_count != pages:
            self._repo.update_document_view_state(doc.id, doc.last_page, doc.last_zoom, page_count=pages)
            doc.page_count = pages

        stored_zoom = float(doc.last_zoom or 1.0)
        # A stored zoom of exactly 1.0 is the default: open fitted to width instead.
        self._fit_mode = abs(stored_zoom - 1.0) < 1e-6
        self._zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, stored_zoom))
        self._fit_btn.setChecked(self._fit_mode)
        self._current_page = max(1, min(pages, int(doc.last_page or 1)))
        self._match_pages = []
        self._match_cursor = -1
        self._last_query = ""
        self._search_status.setText("")

        self._page_spin.blockSignals(True)
        self._page_spin.setMaximum(pages)
        self._page_spin.setValue(self._current_page)
        self._page_spin.blockSignals(False)
        self._page_total_lbl.setText(f"/ {pages}")
        self._prev_btn.setEnabled(self._current_page > 1)
        self._next_btn.setEnabled(self._current_page < pages)

        self._sync_empty_state()
        if self._fit_mode:
            self._zoom = self._fit_zoom_for_viewport()
        self._render_current_page()
        self._reload_annotations_list()
        self.document_changed.emit(doc)

    @property
    def current_document(self) -> Optional[StudyDocument]:
        return self._current_doc

    @property
    def current_page(self) -> int:
        return self._current_page

    def _prompt_upload_pdf(self) -> None:
        if self._subject_id is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Upload Study PDF", "", "PDF Documents (*.pdf);;All Files (*.*)"
        )
        if not file_path:
            return
        self.import_pdf_file(Path(file_path))

    def import_pdf_file(self, path: Path, topic_id: Optional[int] = None) -> Optional[StudyDocument]:
        if self._subject_id is None:
            return None
        try:
            doc = self._repo.import_study_pdf(self._subject_id, Path(path), topic_id=topic_id)
            self.reload_documents(select_doc_id=doc.id)
        except Exception as exc:
            QMessageBox.warning(self, "Upload Failed", f"Could not import PDF:\n{exc}")
            return None
        # Scan the fresh upload for questions and offer them (non-blocking banner).
        self._scan_and_offer_questions()
        return doc

    def _remove_current_pdf(self) -> None:
        if self._current_doc is None:
            return
        answer = QMessageBox.question(
            self,
            "Remove PDF Document?",
            f"Remove '{self._current_doc.title}' from this subject?\n"
            "Your saved questions remain intact, while bookmarks/highlights on this PDF will be removed.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        doc_id = self._current_doc.id
        self._close_pdf_doc()
        self._current_doc = None
        if doc_id is not None:
            self._repo.delete_study_document(doc_id)
        self.reload_documents()

    # ─── Navigation, Zoom & Render ──────────────────────────────────────────

    def _on_page_spin_changed(self, value: int) -> None:
        self.go_to_page(value)

    def go_to_page(self, page_number: int, document_id: Optional[int] = None) -> None:
        if document_id is not None and (self._current_doc is None or self._current_doc.id != document_id):
            idx = self._doc_combo.findData(document_id)
            if idx >= 0:
                self._doc_combo.setCurrentIndex(idx)
        if self._current_doc is None or self._pdf_doc.pageCount() <= 0:
            return
        count = self._pdf_doc.pageCount()
        clamped = max(1, min(count, int(page_number)))
        changed = clamped != self._current_page
        self._current_page = clamped
        self._page_spin.blockSignals(True)
        self._page_spin.setValue(clamped)
        self._page_spin.blockSignals(False)
        self._prev_btn.setEnabled(clamped > 1)
        self._next_btn.setEnabled(clamped < count)
        self._repo.update_document_view_state(self._current_doc.id, self._current_page, self._stored_zoom())
        self._render_current_page()
        if changed:
            self._scroll.verticalScrollBar().setValue(0)

    def _stored_zoom(self) -> float:
        # Persist 1.0 while fitted so the document re-opens fitted to width.
        return 1.0 if self._fit_mode else self._zoom

    def set_zoom(self, zoom_factor: float, keep_fit: bool = False) -> None:
        self._zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, round(float(zoom_factor), 2)))
        if not keep_fit:
            self._fit_mode = False
            self._fit_btn.setChecked(False)
        self._zoom_lbl.setText(f"{int(round(self._zoom * 100))}%")
        if self._current_doc is not None:
            self._repo.update_document_view_state(self._current_doc.id, self._current_page, self._stored_zoom())
        self._render_current_page()

    def _fit_zoom_for_viewport(self) -> float:
        if self._pdf_doc.pageCount() <= 0:
            return self._zoom
        pt_size = self._pdf_doc.pagePointSize(max(0, self._current_page - 1))
        sb = self._scroll.verticalScrollBar().sizeHint().width()
        viewport_w = max(320, self._scroll.width() - 2 * _PAGE_MARGIN - sb - 4)
        return max(_MIN_ZOOM, min(_MAX_ZOOM, viewport_w / max(1.0, pt_size.width() * _PT_SCALE)))

    def fit_width(self) -> None:
        if self._pdf_doc.pageCount() <= 0:
            self._fit_btn.setChecked(False)
            return
        self._fit_mode = True
        self._fit_btn.setChecked(True)
        self.set_zoom(self._fit_zoom_for_viewport(), keep_fit=True)

    def _refit_if_needed(self) -> None:
        if self._fit_mode and self._current_doc is not None:
            new_zoom = self._fit_zoom_for_viewport()
            if abs(new_zoom - self._zoom) > 0.01:
                self._zoom = round(new_zoom, 2)
                self._render_current_page()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refit_timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refit_timer.start()

    def _show_zoom_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Fit to width", self.fit_width)
        menu.addSeparator()
        for pct in (50, 75, 100, 125, 150, 200, 300):
            menu.addAction(f"{pct}%", lambda p=pct: self.set_zoom(p / 100.0))
        menu.exec(self._zoom_lbl.mapToGlobal(self._zoom_lbl.rect().bottomLeft()))

    def _set_invert(self, on: bool) -> None:
        self._invert = bool(on)
        self._render_current_page()

    def _render_current_page(self) -> None:
        if self._current_doc is None or self._pdf_doc.status() != QPdfDocument.Status.Ready:
            return
        page_idx = self._current_page - 1
        if page_idx < 0 or page_idx >= self._pdf_doc.pageCount():
            return
        pt_size = self._pdf_doc.pagePointSize(page_idx)
        dpr = max(1.0, self.devicePixelRatioF())
        scale = self._zoom * _PT_SCALE * dpr
        render_size = QSize(
            max(120, int(round(pt_size.width() * scale))),
            max(160, int(round(pt_size.height() * scale))),
        )
        image = self._pdf_doc.render(page_idx, render_size)
        if not image.isNull():
            # Flatten onto white paper so text is always dark-on-light.
            flat = QImage(image.size(), QImage.Format.Format_RGB32)
            flat.fill(QColor("#FFFFFF"))
            p = QPainter(flat)
            p.drawImage(0, 0, image)
            p.end()
            if self._invert:
                flat.invertPixels()
            flat.setDevicePixelRatio(dpr)
            image = flat
        highlights = self._repo.get_pdf_annotations(
            self._current_doc.id, page_number=self._current_page, kind="highlight"
        )

        search_rects: List[QRectF] = []
        if self._search_edit.text().strip() and self._match_pages:
            try:
                for lnk in self._search_model.resultsOnPage(page_idx):
                    search_rects.extend(lnk.rectangles())
            except Exception:
                pass

        self._zoom_lbl.setText(f"{int(round(self._zoom * 100))}%")
        self._canvas.set_render_state(
            self._pdf_doc, page_idx, self._zoom, image, pt_size, highlights, search_rects, invert=self._invert
        )
        self._desk.update()

    # Mouse wheel: Ctrl zooms; scrolling past the page edge flips pages.
    def eventFilter(self, obj, event) -> bool:
        if obj is self._scroll.viewport() and event.type() == QEvent.Type.Wheel and self._current_doc is not None:
            dy = event.angleDelta().y()
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.set_zoom(self._zoom + (0.1 if dy > 0 else -0.1))
                return True
            vbar = self._scroll.verticalScrollBar()
            at_bottom = vbar.value() >= vbar.maximum()
            at_top = vbar.value() <= vbar.minimum()
            if dy < 0 and at_bottom and self._current_page < self._pdf_doc.pageCount():
                if self._wheel_flip_armed or vbar.maximum() == 0:
                    self._wheel_flip_armed = False
                    self.go_to_page(self._current_page + 1)
                    vbar.setValue(0)
                else:
                    self._wheel_flip_armed = True  # one extra notch at the edge flips the page
                return True
            if dy > 0 and at_top and self._current_page > 1:
                if self._wheel_flip_armed or vbar.maximum() == 0:
                    self._wheel_flip_armed = False
                    self.go_to_page(self._current_page - 1)
                    QTimer.singleShot(0, lambda: vbar.setValue(vbar.maximum()))
                else:
                    self._wheel_flip_armed = True
                return True
            self._wheel_flip_armed = False
        return super().eventFilter(obj, event)

    # ─── Search ─────────────────────────────────────────────────────────────

    def _on_search_text_edited(self, text: str) -> None:
        if not text.strip():
            self._match_pages = []
            self._match_cursor = -1
            self._last_query = ""
            self._search_status.setText("")
            self._render_current_page()

    def _collect_match_pages(self, query: str) -> List[int]:
        q_lower = query.lower()
        return [
            p + 1
            for p in range(self._pdf_doc.pageCount())
            if q_lower in self._pdf_doc.getAllText(p).text().lower()
        ]

    def search_text(self, step: int = 1) -> None:
        query = self._search_edit.text().strip()
        if not query or self._pdf_doc.status() != QPdfDocument.Status.Ready:
            self._search_status.setText("")
            self._match_pages = []
            self._render_current_page()
            return

        if query != self._last_query:
            self._search_model.setSearchString(query)
            self._last_query = query
            self._match_pages = self._collect_match_pages(query)
            # Start from the first match at/after the current page.
            after = [i for i, p in enumerate(self._match_pages) if p >= self._current_page]
            self._match_cursor = after[0] if after else 0
        elif self._match_pages:
            self._match_cursor = (self._match_cursor + step) % len(self._match_pages)

        if not self._match_pages:
            self._match_cursor = -1
            self._search_status.setText("No matches")
            self._render_current_page()
            return

        target_page = self._match_pages[self._match_cursor]
        n = len(self._match_pages)
        self._search_status.setText(f"Page {self._match_cursor + 1} of {n} with matches" if n > 1 else "1 page")
        if target_page == self._current_page:
            self._render_current_page()
        else:
            self.go_to_page(target_page)

    def search_previous(self) -> None:
        self.search_text(step=-1)

    # ─── Highlights, Bookmarks & Question Creation ──────────────────────────

    def _set_highlight_color(self, value: str) -> None:
        self._highlight_color = value
        for sw, (_n, v) in zip(self._swatches, _HIGHLIGHT_COLORS):
            sw.setChecked(v == value)
        idx = self._hl_color_combo.findData(value)
        if idx >= 0:
            self._hl_color_combo.setCurrentIndex(idx)

    def _on_selection_changed(self, text: str, _rects: list) -> None:
        self._make_q_btn.setText("Add selection as question" if text else "Add as question")

    def _highlight_current_selection(self) -> None:
        text, rects = self._canvas.get_current_selection()
        if not text and not rects:
            QMessageBox.information(self, "Select PDF Text", "Drag across text on the page first, then highlight it.")
            return
        self._save_highlight_from_canvas(text, rects)

    def _save_highlight_from_canvas(self, text: str, norm_rects: list) -> None:
        if self._current_doc is None:
            return
        ann = StudyPdfAnnotation(
            document_id=self._current_doc.id,
            page_number=self._current_page,
            kind="highlight",
            color=self._highlight_color,
            selected_text=text,
            rects_json=json.dumps(norm_rects),
        )
        self._repo.save_pdf_annotation(ann)
        self._render_current_page()
        self._reload_annotations_list()

    def add_bookmark_on_current_page(self) -> None:
        if self._current_doc is None:
            return
        note, ok = QInputDialog.getText(
            self, "Bookmark Page", f"Label for page {self._current_page}:", text=f"Page {self._current_page}"
        )
        if not ok:
            return
        self._repo.save_pdf_annotation(
            StudyPdfAnnotation(
                document_id=self._current_doc.id,
                page_number=self._current_page,
                kind="bookmark",
                note_text=note.strip() or f"Page {self._current_page}",
            )
        )
        self._reload_annotations_list()

    def add_note_on_current_page(self) -> None:
        if self._current_doc is None:
            return
        note, ok = QInputDialog.getMultiLineText(self, "Page Note", f"Note for page {self._current_page}:")
        if not ok or not note.strip():
            return
        self._repo.save_pdf_annotation(
            StudyPdfAnnotation(
                document_id=self._current_doc.id,
                page_number=self._current_page,
                kind="note",
                note_text=note.strip(),
            )
        )
        self._reload_annotations_list()

    def _emit_create_question_from_selection(self) -> None:
        text, _ = self._canvas.get_current_selection()
        self._emit_create_question_text(text)
        self._canvas.clear_selection()

    def _emit_create_question_text(self, text: str) -> None:
        if self._current_doc is None:
            return
        self.create_question_from_selection.emit(text.strip(), int(self._current_doc.id or 0), self._current_page)

    def _toggle_annotations(self, checked: bool) -> None:
        self._drawer.setVisible(bool(checked))
        self._refit_timer.start()

    def _reload_annotations_list(self) -> None:
        self._ann_list.clear()
        count = 0
        if self._current_doc is not None:
            for ann in self._repo.get_pdf_annotations(self._current_doc.id):
                prefix = {"bookmark": "Bookmark", "highlight": "Highlight", "note": "Note"}.get(ann.kind, ann.kind)
                snippet = (ann.note_text or ann.selected_text or "").replace("\n", " ").strip()
                if len(snippet) > 90:
                    snippet = snippet[:87] + "…"
                item = QListWidgetItem(f"p.{ann.page_number} · {prefix}\n{snippet}")
                icon = {"bookmark": "bookmark", "highlight": "highlighter", "note": "note"}.get(ann.kind, "info")
                item.setIcon(get_icon(icon, ann.color if ann.kind == "highlight" and ann.color else "text_sub", 16))
                item.setData(Qt.ItemDataRole.UserRole, (ann.id, ann.page_number))
                self._ann_list.addItem(item)
                count += 1
        self._ann_empty.setVisible(count == 0)
        self._ann_toggle.setToolTip(f"Bookmarks, highlights & notes ({count})")

    def _on_annotation_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if data:
            self.go_to_page(int(data[1]))

    def _delete_selected_annotation(self) -> None:
        item = self._ann_list.currentItem()
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if data:
            self._repo.delete_pdf_annotation(int(data[0]))
            self._render_current_page()
            self._reload_annotations_list()

    # ─── Automatic question detection ───────────────────────────────────────

    def page_texts(self) -> List[str]:
        """Plain text of every page of the open document."""
        if self._pdf_doc.status() != QPdfDocument.Status.Ready:
            return []
        return [self._pdf_doc.getAllText(i).text() for i in range(self._pdf_doc.pageCount())]

    def scan_questions(self) -> List[DetectedQuestion]:
        try:
            self._detected = extract_questions(self.page_texts())
        except Exception:
            self._detected = []
        return list(self._detected)

    def _scan_and_offer_questions(self) -> None:
        found = self.scan_questions()
        if found:
            n = len(found)
            self._detect_lbl.setText(
                f"<b>{n} question{'s' if n != 1 else ''} found</b> in this PDF. "
                "Review them and add the ones you want to solve."
            )
            self._detect_banner.setVisible(True)
        else:
            self._detect_banner.setVisible(False)

    def detect_questions(self) -> None:
        """Toolbar action: scan and open the review dialog straight away."""
        if self._current_doc is None:
            return
        found = self.scan_questions()
        if not found:
            QMessageBox.information(
                self,
                "No questions found",
                "Notch couldn't find numbered questions (like '1.', 'Q2)' or 'Question 3:') in this PDF.\n\n"
                "Scanned PDFs (photos of pages) have no text to read. You can still select text on the page "
                "and use 'Add as question'.",
            )
            return
        self._emit_review_detected()

    def _emit_review_detected(self) -> None:
        if self._current_doc is None:
            return
        if not self._detected:
            self.scan_questions()
        self._detect_banner.setVisible(False)
        self.review_detected_questions_requested.emit(int(self._current_doc.id or 0), list(self._detected))

    def close_document_handles(self) -> None:
        """Explicit cleanup to close PDF buffers on teardown."""
        self._close_pdf_doc()

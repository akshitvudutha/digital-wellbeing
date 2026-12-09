"""Interactive study PDF Reader widget with zoom, search, highlights, bookmarks, notes & question extraction."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QImage, QPainter, QPixmap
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
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui.widgets.flow_layout import FlowLayout

from database.models import StudyDocument, StudyPdfAnnotation
from database.repository import Repository


_HIGHLIGHT_COLORS = [
    ("Amber", "#F59E0B"),
    ("Emerald", "#10B981"),
    ("Sky", "#38BDF8"),
    ("Rose", "#F43F5E"),
]


class _PdfPageCanvas(QWidget):
    """Custom page surface rendering PDF page bitmap, persistent highlights, search boxes & text selection."""

    selection_changed = Signal(str, list)  # text, normalized_rects [[x0,y0,x1,y1], ...]
    create_question_requested = Signal(str)
    highlight_requested = Signal(str, list)
    bookmark_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self._page_image: Optional[QImage] = None
        self._page_pt_size = QSize(595, 842)
        self._doc: Optional[QPdfDocument] = None
        self._page_index = 0
        self._zoom = 1.0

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

        if image is not None and not image.isNull():
            # Logical widget size at 96dpi ~ point * zoom * 1.25 for comfortable desktop legibility
            scale = self._point_to_widget_scale()
            w = max(120, int(round(self._page_pt_size.width() * scale)))
            h = max(160, int(round(self._page_pt_size.height() * scale)))
            self.setFixedSize(w, h)
        else:
            self.setFixedSize(620, 400)
        self.update()

    def _point_to_widget_scale(self) -> float:
        return self._zoom * 1.25

    def _widget_to_point(self, pos: QPoint) -> QPointF:
        scale = self._point_to_widget_scale()
        return QPointF(pos.x() / scale, pos.y() / scale)

    def _normalized_from_pt_rects(self, pt_rects: List[QRectF]) -> list[list[float]]:
        pw = max(1.0, float(self._page_pt_size.width()))
        ph = max(1.0, float(self._page_pt_size.height()))
        out = []
        for r in pt_rects:
            out.append([
                round(r.left() / pw, 5),
                round(r.top() / ph, 5),
                round(r.right() / pw, 5),
                round(r.bottom() / ph, 5),
            ])
        return out

    def get_current_selection(self) -> tuple[str, list[list[float]]]:
        return self._selection_text, self._normalized_from_pt_rects(self._selection_rects_pt)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._doc is not None:
            self._dragging = True
            self._drag_start_pt = self._widget_to_point(event.position().toPoint())
            self._selection_rects_pt = []
            self._selection_text = ""
            self.selection_changed.emit("", [])
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and self._doc is not None and self._drag_start_pt is not None:
            end_pt = self._widget_to_point(event.position().toPoint())
            self._update_selection(self._drag_start_pt, end_pt)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self._doc is not None and self._drag_start_pt is not None:
                end_pt = self._widget_to_point(event.position().toPoint())
                self._update_selection(self._drag_start_pt, end_pt)
        super().mouseReleaseEvent(event)

    def _update_selection(self, p1: QPointF, p2: QPointF) -> None:
        if self._doc is None or self._doc.status() != QPdfDocument.Status.Ready:
            return
        try:
            sel = self._doc.getSelection(self._page_index, p1, p2)
            self._selection_text = sel.text().strip()
            self._selection_rects_pt = [poly.boundingRect() for poly in sel.bounds()]
            norm = self._normalized_from_pt_rects(self._selection_rects_pt)
            self.selection_changed.emit(self._selection_text, norm)
            self.update()
        except Exception:
            pass

    def contextMenuEvent(self, event) -> None:
        if self._doc is None:
            return
        menu = QMenu(self)
        if self._selection_text:
            act_copy = QAction("Copy Selected Text", menu)
            act_copy.triggered.connect(lambda: QApplication.clipboard().setText(self._selection_text))
            menu.addAction(act_copy)

            act_hl = QAction("Highlight Selection", menu)
            act_hl.triggered.connect(
                lambda: self.highlight_requested.emit(
                    self._selection_text,
                    self._normalized_from_pt_rects(self._selection_rects_pt),
                )
            )
            menu.addAction(act_hl)

            act_q = QAction("Create Question from Selection", menu)
            act_q.triggered.connect(lambda: self.create_question_requested.emit(self._selection_text))
            menu.addAction(act_q)
            menu.addSeparator()

        act_bm = QAction("Bookmark This Page", menu)
        act_bm.triggered.connect(self.bookmark_requested.emit)
        menu.addAction(act_bm)
        menu.exec(event.globalPos())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if self._page_image is None or self._page_image.isNull():
            painter.fillRect(self.rect(), QColor(24, 28, 36))
            painter.setPen(QColor(160, 174, 192))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Upload or select a PDF document to begin studying.",
            )
            return

        painter.drawImage(self.rect(), self._page_image)
        w = float(self.width())
        h = float(self.height())
        scale = self._point_to_widget_scale()

        # 1. Persistent highlights
        for ann in self._saved_highlights:
            try:
                rects = json.loads(ann.rects_json or "[]")
            except Exception:
                rects = []
            col = QColor(ann.color or "#F59E0B")
            col.setAlpha(85)
            painter.setBrush(col)
            painter.setPen(Qt.PenStyle.NoPen)
            for item in rects:
                if len(item) == 4:
                    x0, y0, x1, y1 = item
                    painter.drawRect(QRectF(x0 * w, y0 * h, max(4.0, (x1 - x0) * w), max(4.0, (y1 - y0) * h)))

        # 2. Search result highlights
        if self._search_rects:
            sc = QColor(56, 189, 248, 105)
            painter.setBrush(sc)
            painter.setPen(QColor(56, 189, 248, 200))
            for r in self._search_rects:
                painter.drawRect(QRectF(r.x() * scale, r.y() * scale, r.width() * scale, r.height() * scale))

        # 3. Active selection rects
        if self._selection_rects_pt:
            sel_col = QColor(16, 185, 129, 95)
            painter.setBrush(sel_col)
            painter.setPen(Qt.PenStyle.NoPen)
            for r in self._selection_rects_pt:
                painter.drawRect(QRectF(r.x() * scale, r.y() * scale, r.width() * scale, r.height() * scale))


class PdfReaderWidget(QWidget):
    """Full PDF viewer with upload, navigation, zoom, search, highlights, bookmarks, and question creation."""

    create_question_from_selection = Signal(str, int, int)  # text, document_id, page_number (1-based)
    document_changed = Signal(object)  # StudyDocument or None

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
        self._highlight_color = _HIGHLIGHT_COLORS[0][1]
        self._match_pages: List[int] = []  # 1-based pages matching current search
        self._match_cursor = -1

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # Row 1: Document selector + upload + delete + page controls
        bar1 = QHBoxLayout()
        bar1.setSpacing(6)

        self._doc_combo = QComboBox()
        self._doc_combo.setMinimumWidth(140)
        self._doc_combo.currentIndexChanged.connect(self._on_doc_combo_changed)
        bar1.addWidget(self._doc_combo, 1)

        upload_btn = QPushButton("+ Upload PDF")
        upload_btn.setObjectName("sw_primary_btn")
        upload_btn.clicked.connect(self._prompt_upload_pdf)
        bar1.addWidget(upload_btn)

        self._remove_pdf_btn = QPushButton("Remove")
        self._remove_pdf_btn.setObjectName("sw_danger_btn")
        self._remove_pdf_btn.clicked.connect(self._remove_current_pdf)
        bar1.addWidget(self._remove_pdf_btn)
        root.addLayout(bar1)

        # Row 2: Page nav, zoom, search. Wraps onto extra lines on narrow
        # windows or large system fonts instead of forcing the page wider.
        bar2 = FlowLayout(hSpacing=6, vSpacing=6)

        self._prev_btn = QPushButton("◀")
        self._prev_btn.setObjectName("sw_secondary_btn")
        self._prev_btn.setFixedWidth(30)
        self._prev_btn.clicked.connect(lambda: self.go_to_page(self._current_page - 1))
        bar2.addWidget(self._prev_btn)

        self._page_spin = QSpinBox()
        self._page_spin.setMinimum(1)
        self._page_spin.setMaximum(1)
        self._page_spin.valueChanged.connect(self._on_page_spin_changed)
        bar2.addWidget(self._page_spin)

        self._page_total_lbl = QLabel("/ 0")
        self._page_total_lbl.setObjectName("sw_hint")
        bar2.addWidget(self._page_total_lbl)

        self._next_btn = QPushButton("▶")
        self._next_btn.setObjectName("sw_secondary_btn")
        self._next_btn.setFixedWidth(30)
        self._next_btn.clicked.connect(lambda: self.go_to_page(self._current_page + 1))
        bar2.addWidget(self._next_btn)

        zoom_out = QPushButton("−")
        zoom_out.setObjectName("sw_secondary_btn")
        zoom_out.setFixedWidth(28)
        zoom_out.clicked.connect(lambda: self.set_zoom(self._zoom - 0.15))
        bar2.addWidget(zoom_out)

        self._zoom_lbl = QLabel("100%")
        self._zoom_lbl.setObjectName("sw_hint")
        self._zoom_lbl.setMinimumWidth(42)
        self._zoom_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar2.addWidget(self._zoom_lbl)

        zoom_in = QPushButton("+")
        zoom_in.setObjectName("sw_secondary_btn")
        zoom_in.setFixedWidth(28)
        zoom_in.clicked.connect(lambda: self.set_zoom(self._zoom + 0.15))
        bar2.addWidget(zoom_in)

        fit_btn = QPushButton("Fit Width")
        fit_btn.setObjectName("sw_secondary_btn")
        fit_btn.clicked.connect(self.fit_width)
        bar2.addWidget(fit_btn)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search inside PDF...")
        self._search_edit.setMinimumWidth(160)
        self._search_edit.returnPressed.connect(self.search_text)
        bar2.addWidget(self._search_edit)

        search_next_btn = QPushButton("Find")
        search_next_btn.setObjectName("sw_secondary_btn")
        search_next_btn.clicked.connect(self.search_text)
        bar2.addWidget(search_next_btn)

        self._search_status = QLabel("")
        self._search_status.setObjectName("sw_hint")
        bar2.addWidget(self._search_status)
        root.addLayout(bar2)

        # Row 3: Study annotation tools (Highlight color, highlight action, bookmark, note, extract question)
        bar3 = FlowLayout(hSpacing=6, vSpacing=6)

        self._hl_color_combo = QComboBox()
        for cname, cval in _HIGHLIGHT_COLORS:
            self._hl_color_combo.addItem(f"Highlight: {cname}", cval)
        self._hl_color_combo.currentIndexChanged.connect(
            lambda _: setattr(self, "_highlight_color", str(self._hl_color_combo.currentData()))
        )
        bar3.addWidget(self._hl_color_combo)

        self._hl_btn = QPushButton("Highlight")
        self._hl_btn.setObjectName("sw_tool_btn")
        self._hl_btn.clicked.connect(self._highlight_current_selection)
        bar3.addWidget(self._hl_btn)

        bm_btn = QPushButton("Bookmark Page")
        bm_btn.setObjectName("sw_tool_btn")
        bm_btn.clicked.connect(self.add_bookmark_on_current_page)
        bar3.addWidget(bm_btn)

        note_btn = QPushButton("+ Page Note")
        note_btn.setObjectName("sw_tool_btn")
        note_btn.clicked.connect(self.add_note_on_current_page)
        bar3.addWidget(note_btn)

        self._make_q_btn = QPushButton("+ Question from Selection")
        self._make_q_btn.setObjectName("sw_primary_btn")
        self._make_q_btn.clicked.connect(self._emit_create_question_from_selection)
        bar3.addWidget(self._make_q_btn)
        root.addLayout(bar3)

        # Splitter: PDF Canvas + Bookmarks/Highlights drawer
        splitter = QSplitter(Qt.Orientation.Vertical)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(False)
        self._scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._canvas = _PdfPageCanvas()
        self._canvas.highlight_requested.connect(self._save_highlight_from_canvas)
        self._canvas.create_question_requested.connect(self._emit_create_question_text)
        self._canvas.bookmark_requested.connect(self.add_bookmark_on_current_page)
        self._scroll.setWidget(self._canvas)
        splitter.addWidget(self._scroll)

        # Annotations / Bookmarks drawer
        drawer = QFrame()
        drawer.setObjectName("sw_inner_card")
        dl = QVBoxLayout(drawer)
        dl.setContentsMargins(10, 8, 10, 8)
        dl.setSpacing(4)
        dl_hdr = QHBoxLayout()
        dl_title = QLabel("Bookmarks, Highlights & Page Annotations (click to jump)")
        dl_title.setWordWrap(True)
        dl_hdr.addWidget(dl_title, 1)
        del_ann_btn = QPushButton("Delete Selected")
        del_ann_btn.setObjectName("sw_secondary_btn")
        del_ann_btn.clicked.connect(self._delete_selected_annotation)
        dl_hdr.addWidget(del_ann_btn)
        dl.addLayout(dl_hdr)

        self._ann_list = QListWidget()
        self._ann_list.setMaximumHeight(110)
        self._ann_list.itemClicked.connect(self._on_annotation_clicked)
        dl.addWidget(self._ann_list)
        splitter.addWidget(drawer)
        splitter.setSizes([520, 120])

        root.addWidget(splitter, 1)

    # ─── Document Lifecycle ──────────────────────────────────────────────────

    def set_subject(self, subject_id: Optional[int], select_doc_id: Optional[int] = None) -> None:
        self._subject_id = subject_id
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
            label = f"{doc.title} ({doc.page_count}p)" if doc.page_count else doc.title
            self._doc_combo.addItem(label, doc.id)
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

        # Load from in-memory QBuffer so Windows never holds a file handle lock!
        self._pdf_bytes = QByteArray(raw)
        self._pdf_buffer = QBuffer(self._pdf_bytes, self)
        self._pdf_buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._pdf_doc.load(self._pdf_buffer)

        pages = max(1, self._pdf_doc.pageCount())
        if doc.page_count != pages:
            self._repo.update_document_view_state(doc.id, doc.last_page, doc.last_zoom, page_count=pages)
            doc.page_count = pages

        self._zoom = max(0.4, min(3.0, float(doc.last_zoom or 1.0)))
        self._current_page = max(1, min(pages, int(doc.last_page or 1)))
        self._match_pages = []
        self._match_cursor = -1
        self._search_status.setText("")

        self._page_spin.blockSignals(True)
        self._page_spin.setMaximum(pages)
        self._page_spin.setValue(self._current_page)
        self._page_spin.blockSignals(False)
        self._page_total_lbl.setText(f"/ {pages}")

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
            self,
            "Upload Study PDF",
            "",
            "PDF Documents (*.pdf);;All Files (*.*)",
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
            return doc
        except Exception as exc:
            QMessageBox.warning(self, "Upload Failed", f"Could not import PDF:\n{exc}")
            return None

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
        clamped = max(1, min(self._pdf_doc.pageCount(), int(page_number)))
        self._current_page = clamped
        self._page_spin.blockSignals(True)
        self._page_spin.setValue(clamped)
        self._page_spin.blockSignals(False)
        self._repo.update_document_view_state(self._current_doc.id, self._current_page, self._zoom)
        self._render_current_page()

    def set_zoom(self, zoom_factor: float) -> None:
        self._zoom = max(0.4, min(3.0, round(float(zoom_factor), 2)))
        self._zoom_lbl.setText(f"{int(round(self._zoom * 100))}%")
        if self._current_doc is not None:
            self._repo.update_document_view_state(self._current_doc.id, self._current_page, self._zoom)
        self._render_current_page()

    def fit_width(self) -> None:
        if self._pdf_doc.pageCount() <= 0:
            return
        pt_size = self._pdf_doc.pagePointSize(self._current_page - 1)
        viewport_w = max(320, self._scroll.viewport().width() - 28)
        new_zoom = viewport_w / max(1.0, pt_size.width() * 1.25)
        self.set_zoom(new_zoom)

    def _render_current_page(self) -> None:
        if self._current_doc is None or self._pdf_doc.status() != QPdfDocument.Status.Ready:
            return
        page_idx = self._current_page - 1
        if page_idx < 0 or page_idx >= self._pdf_doc.pageCount():
            return
        pt_size = self._pdf_doc.pagePointSize(page_idx)
        dpr = max(1.0, self.devicePixelRatioF())
        scale = self._zoom * 1.25 * dpr
        render_size = QSize(
            max(120, int(round(pt_size.width() * scale))),
            max(160, int(round(pt_size.height() * scale))),
        )
        image = self._pdf_doc.render(page_idx, render_size)
        highlights = self._repo.get_pdf_annotations(
            self._current_doc.id, page_number=self._current_page, kind="highlight"
        )

        search_rects: List[QRectF] = []
        query = self._search_edit.text().strip()
        if query:
            try:
                links = self._search_model.resultsOnPage(page_idx)
                for lnk in links:
                    search_rects.extend(lnk.rectangles())
            except Exception:
                pass

        self._zoom_lbl.setText(f"{int(round(self._zoom * 100))}%")
        self._canvas.set_render_state(
            self._pdf_doc, page_idx, self._zoom, image, pt_size, highlights, search_rects
        )

    # ─── Search ─────────────────────────────────────────────────────────────

    def search_text(self) -> None:
        query = self._search_edit.text().strip()
        if not query or self._pdf_doc.status() != QPdfDocument.Status.Ready:
            self._search_status.setText("")
            self._match_pages = []
            self._render_current_page()
            return

        self._search_model.setSearchString(query)
        q_lower = query.lower()
        pages_found = []
        for p in range(self._pdf_doc.pageCount()):
            page_txt = self._pdf_doc.getAllText(p).text()
            if q_lower in page_txt.lower():
                pages_found.append(p + 1)

        if not pages_found:
            self._match_pages = []
            self._match_cursor = -1
            self._search_status.setText("No matches")
            self._render_current_page()
            return

        if pages_found != self._match_pages:
            self._match_pages = pages_found
            self._match_cursor = 0
        else:
            self._match_cursor = (self._match_cursor + 1) % len(self._match_pages)

        target_page = self._match_pages[self._match_cursor]
        self._search_status.setText(f"{self._match_cursor + 1}/{len(self._match_pages)} pgs")
        self.go_to_page(target_page)

    # ─── Highlights, Bookmarks & Question Creation ──────────────────────────

    def _highlight_current_selection(self) -> None:
        text, rects = self._canvas.get_current_selection()
        if not text and not rects:
            QMessageBox.information(
                self,
                "Select PDF Text",
                "Drag across text on the PDF page first to highlight it.",
            )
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
            self,
            "Bookmark Page",
            f"Label for page {self._current_page} bookmark:",
            text=f"Page {self._current_page}",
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
        note, ok = QInputDialog.getMultiLineText(
            self,
            "Add Page Annotation",
            f"Note for page {self._current_page}:",
        )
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

    def _emit_create_question_text(self, text: str) -> None:
        if self._current_doc is None:
            return
        self.create_question_from_selection.emit(
            text.strip(),
            int(self._current_doc.id or 0),
            self._current_page,
        )

    def _reload_annotations_list(self) -> None:
        self._ann_list.clear()
        if self._current_doc is None:
            return
        for ann in self._repo.get_pdf_annotations(self._current_doc.id):
            prefix = {"bookmark": "🔖 Bookmark", "highlight": "🖍 Highlight", "note": "📝 Note"}.get(
                ann.kind, ann.kind
            )
            snippet = (ann.note_text or ann.selected_text or "").replace("\n", " ").strip()
            if len(snippet) > 90:
                snippet = snippet[:87] + "..."
            item = QListWidgetItem(f"P.{ann.page_number} · {prefix}: {snippet}")
            item.setData(Qt.ItemDataRole.UserRole, (ann.id, ann.page_number))
            self._ann_list.addItem(item)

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

    def close_document_handles(self) -> None:
        """Explicit cleanup to close PDF buffers on teardown."""
        self._close_pdf_doc()

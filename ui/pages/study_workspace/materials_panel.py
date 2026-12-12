"""Materials primary section consolidating PDF Reader, Uploaded Documents, Notes & Formula Library."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from database.repository import Repository
from ui.pages.study_workspace._style import clear_layout, make_status_pill
from ui.pages.study_workspace.formula_panel import FormulaLibraryPanel
from ui.pages.study_workspace.notes_panel import SubjectNotesPanel
from ui.pages.study_workspace.pdf_questions_panel import PdfQuestionsPanel
from ui.widgets.flow_layout import FlowLayout


def _fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    if num_bytes >= 1024:
        return f"{max(1, num_bytes // 1024)} KB"
    return f"{max(0, num_bytes)} B"


class MaterialsSectionPanel(QWidget):
    """Materials section unifying PDF Reader, Document Library, Notes & Formula Sheet."""

    SUB_PDF = 0
    SUB_DOCUMENTS = 1
    SUB_NOTES = 2
    SUB_FORMULAS = 3

    open_practice_question_requested = Signal(int)
    data_updated = Signal()

    def __init__(
        self,
        repo: Repository,
        pdf_panel: PdfQuestionsPanel,
        notes_panel: SubjectNotesPanel,
        formula_panel: FormulaLibraryPanel,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._pdf_panel = pdf_panel
        self._notes_panel = notes_panel
        self._formula_panel = formula_panel
        self._subject_id: Optional[int] = None
        self._last_created_qid: Optional[int] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Compact inline sub-section switcher (no heavy nested tab chrome).
        # Wraps on narrow windows so the counts never force the page wider.
        bar = FlowLayout(hSpacing=6, vSpacing=6)
        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)

        self._sub_btns: dict[int, QPushButton] = {}
        for idx, label in [
            (self.SUB_PDF, "PDF Reader"),
            (self.SUB_DOCUMENTS, "Documents (0)"),
            (self.SUB_NOTES, "Notes (0)"),
            (self.SUB_FORMULAS, "Formula Library (0)"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("sw_subnav_btn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btn_group.addButton(btn, idx)
            self._sub_btns[idx] = btn
            bar.addWidget(btn)

        upload_quick = QPushButton("+ Upload PDF")
        upload_quick.setObjectName("sw_secondary_btn")
        upload_quick.clicked.connect(self._upload_pdf)
        bar.addWidget(upload_quick)
        root.addLayout(bar)

        self._btn_group.idClicked.connect(self.show_subview)

        self._stack = QStackedWidget()

        # 0: PDF Reader + unobtrusive notification banner when creating questions from PDF
        pdf_host = QWidget()
        pl = QVBoxLayout(pdf_host)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(6)

        self._created_banner = QFrame()
        self._created_banner.setObjectName("sw_banner_card")
        self._created_banner.setVisible(False)
        bl = QHBoxLayout(self._created_banner)
        bl.setContentsMargins(12, 8, 12, 8)
        self._created_lbl = QLabel("Question added to Practice library.")
        self._created_lbl.setObjectName("sw_hint")
        self._created_lbl.setWordWrap(True)
        bl.addWidget(self._created_lbl, 1)
        jump_btn = QPushButton("Start solving →")
        jump_btn.setObjectName("sw_primary_btn")
        jump_btn.clicked.connect(self._open_last_created_question)
        bl.addWidget(jump_btn)
        dismiss_btn = QPushButton("Dismiss")
        dismiss_btn.setObjectName("sw_secondary_btn")
        dismiss_btn.clicked.connect(lambda: self._created_banner.setVisible(False))
        bl.addWidget(dismiss_btn)
        pl.addWidget(self._created_banner)
        pl.addWidget(self._pdf_panel.pdf_reader_widget, 1)
        self._stack.addWidget(pdf_host)

        # 1: Documents Library
        self._docs_host = self._build_documents_view()
        self._stack.addWidget(self._docs_host)

        # 2: Notes
        self._stack.addWidget(self._notes_panel)

        # 3: Formula Library
        self._stack.addWidget(self._formula_panel)

        root.addWidget(self._stack, 1)

        self._pdf_panel.question_created_from_pdf.connect(self.show_question_created_banner)
        self._pdf_panel.questions_imported.connect(self.show_questions_imported_banner)
        self._pdf_panel.pdf_reader_widget.document_changed.connect(lambda _d: self.refresh_counts())
        self._notes_panel.notes_changed.connect(self.refresh_counts)
        self._formula_panel.data_updated.connect(self.refresh_counts)

        self.show_subview(self.SUB_PDF)

    def _build_documents_view(self) -> QWidget:
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(10)

        hdr = QHBoxLayout()
        title = QLabel("Uploaded PDFs & Study Documents")
        title.setObjectName("sw_section_title")
        hdr.addWidget(title)
        hdr.addStretch()
        up_btn = QPushButton("+ Upload PDF")
        up_btn.setObjectName("sw_primary_btn")
        up_btn.clicked.connect(self._upload_pdf)
        hdr.addWidget(up_btn)
        wl.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        self._docs_layout = QVBoxLayout(container)
        self._docs_layout.setContentsMargins(0, 0, 4, 12)
        self._docs_layout.setSpacing(8)
        scroll.setWidget(container)
        wl.addWidget(scroll, 1)
        return wrap

    def set_subject(self, subject_id: Optional[int]) -> None:
        self._subject_id = subject_id
        self._created_banner.setVisible(False)
        self._last_created_qid = None
        self.refresh_counts()
        self.reload_documents_list()

    def show_subview(self, target: int | str) -> None:
        key_map = {
            "pdf": self.SUB_PDF,
            "documents": self.SUB_DOCUMENTS,
            "notes": self.SUB_NOTES,
            "formulas": self.SUB_FORMULAS,
        }
        idx = key_map[target] if isinstance(target, str) else int(target)
        idx = max(0, min(idx, self._stack.count() - 1))
        if idx in self._sub_btns:
            self._sub_btns[idx].setChecked(True)
        self._stack.setCurrentIndex(idx)
        if idx == self.SUB_DOCUMENTS:
            self.reload_documents_list()
        elif idx == self.SUB_FORMULAS and self._subject_id is not None:
            self._formula_panel.reload_formulas()

    def current_subview(self) -> int:
        return self._stack.currentIndex()

    def refresh_counts(self) -> None:
        if self._subject_id is None:
            docs_n = notes_n = formulas_n = 0
        else:
            docs_n = len(self._repo.get_study_documents(self._subject_id))
            notes_n = len(self._repo.get_study_notes(self._subject_id))
            formulas_n = len(self._repo.get_study_formulas(self._subject_id))
        self._sub_btns[self.SUB_DOCUMENTS].setText(f"Documents ({docs_n})")
        self._sub_btns[self.SUB_NOTES].setText(f"Notes ({notes_n})")
        self._sub_btns[self.SUB_FORMULAS].setText(f"Formula Library ({formulas_n})")
        if self._stack.currentIndex() == self.SUB_DOCUMENTS:
            self.reload_documents_list()

    def reload_documents_list(self) -> None:
        clear_layout(self._docs_layout)
        if self._subject_id is None:
            return
        docs = self._repo.get_study_documents(self._subject_id)
        topic_map = {t.id: t.name for t in self._repo.get_study_topics(self._subject_id)}

        if not docs:
            empty = QLabel(
                "No PDF documents uploaded for this subject yet. Click '+ Upload PDF' to store lecture notes, "
                "assignments, or question banks locally without modifying your original file."
            )
            empty.setObjectName("sw_hint")
            empty.setWordWrap(True)
            self._docs_layout.addWidget(empty)
            self._docs_layout.addStretch()
            return

        for doc in docs:
            card = QFrame()
            card.setObjectName("sw_inner_card")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(10)

            info_col = QVBoxLayout()
            info_col.setSpacing(3)
            t_lbl = QLabel(doc.title)
            t_lbl.setObjectName("sw_section_title")
            t_lbl.setWordWrap(True)
            info_col.addWidget(t_lbl)

            pages_txt = f"{doc.page_count} page{'s' if doc.page_count != 1 else ''}" if doc.page_count else "PDF"
            meta_parts = [doc.original_filename, pages_txt, _fmt_size(doc.file_size_bytes), f"Last page {doc.last_page}"]
            if doc.topic_id and doc.topic_id in topic_map:
                meta_parts.append(f"Topic: {topic_map[doc.topic_id]}")
            m_lbl = QLabel(" · ".join(meta_parts))
            m_lbl.setObjectName("sw_hint")
            m_lbl.setWordWrap(True)
            info_col.addWidget(m_lbl)
            cl.addLayout(info_col, 1)

            open_btn = QPushButton("Open in Reader")
            open_btn.setObjectName("sw_primary_btn")
            open_btn.clicked.connect(lambda _c=False, did=doc.id, pg=doc.last_page: self.open_document(did, pg))
            cl.addWidget(open_btn)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("sw_danger_btn")
            del_btn.clicked.connect(lambda _c=False, did=doc.id, ttl=doc.title: self._delete_document(did, ttl))
            cl.addWidget(del_btn)
            self._docs_layout.addWidget(card)
        self._docs_layout.addStretch()

    def open_document(self, document_id: int, page_number: int = 1) -> None:
        self._pdf_panel.open_document(document_id, page_number)
        self.show_subview(self.SUB_PDF)

    def _upload_pdf(self) -> None:
        if self._subject_id is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(self, "Upload Study PDF", "", "PDF Files (*.pdf)")
        if not file_path:
            return
        doc = self._pdf_panel.pdf_reader_widget.import_pdf_file(Path(file_path))
        if doc is not None:
            self.refresh_counts()
            self.reload_documents_list()
            self.data_updated.emit()

    def _delete_document(self, document_id: int, title: str) -> None:
        ans = QMessageBox.question(
            self,
            "Delete Stored PDF?",
            f"Remove '{title}' and its PDF highlights/bookmarks?\n"
            "(Your original file outside Notch stays untouched, and linked questions remain preserved.)",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._repo.delete_study_document(int(document_id))
            self._pdf_panel.pdf_reader_widget.reload_documents()
            self._pdf_panel.refresh_metadata()
            self.refresh_counts()
            self.reload_documents_list()
            self.data_updated.emit()

    def show_question_created_banner(self, question_id: int) -> None:
        self._last_created_qid = question_id
        self._created_lbl.setText("Question saved from the PDF.")
        self._created_banner.setVisible(True)

    def show_questions_imported_banner(self, count: int, first_question_id: int) -> None:
        self._last_created_qid = first_question_id
        self._created_lbl.setText(
            f"{count} question{'s' if count != 1 else ''} added. Each one has its own space for code attempts, "
            "errors, fixes and rough work."
        )
        self._created_banner.setVisible(True)

    def _open_last_created_question(self) -> None:
        if self._last_created_qid is not None:
            self._created_banner.setVisible(False)
            self.open_practice_question_requested.emit(int(self._last_created_qid))

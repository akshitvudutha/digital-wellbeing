"""Split-pane PDF Reader and Question-based Study Workflow panel."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyQuestion
from database.repository import Repository
from ui.pages.study_workspace._style import QUESTION_STATUS_META
from ui.widgets.pdf_reader_widget import PdfReaderWidget


class PdfQuestionsPanel(QWidget):
    """Combined interactive PDF study reader and linked Question Organizer."""

    open_in_code_requested = Signal(int)      # question_id
    open_in_rough_requested = Signal(int)     # question_id
    send_to_mistake_requested = Signal(int)   # question_id
    open_pdf_requested = Signal(int, int)     # document_id, page_number
    question_created_from_pdf = Signal(int)   # question_id
    questions_imported = Signal(int, int)     # count, first question_id
    data_updated = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._questions: List[StudyQuestion] = []
        self._current_question: Optional[StudyQuestion] = None
        self._dirty = False
        self._loading = False
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left side: PDF Reader
        self._pdf_reader = PdfReaderWidget(repo=self._repo)
        self._pdf_reader.create_question_from_selection.connect(self._create_question_from_pdf)
        self._pdf_reader.document_changed.connect(lambda _d: self._refresh_doc_combo())
        self._pdf_reader.review_detected_questions_requested.connect(self._review_detected_questions)
        splitter.addWidget(self._pdf_reader)

        # Right side: Question Manager & Detail Editor
        self._question_pane = QWidget()
        right = self._question_pane
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        top_hdr = QHBoxLayout()
        hdr_lbl = QLabel("Study Questions & PDF Links")
        hdr_lbl.setObjectName("sw_section_title")
        top_hdr.addWidget(hdr_lbl)
        top_hdr.addStretch()

        new_q_btn = QPushButton("+ New Question")
        new_q_btn.setObjectName("sw_primary_btn")
        new_q_btn.clicked.connect(self.create_blank_question)
        top_hdr.addWidget(new_q_btn)
        rl.addLayout(top_hdr)

        # Filter bar
        filter_row = QHBoxLayout()
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search Q#, title, statement...")
        self._search_edit.textChanged.connect(lambda _: self.reload_questions())
        filter_row.addWidget(self._search_edit, 2)

        self._status_filter = QComboBox()
        self._status_filter.addItem("All Statuses", "all")
        for key, (label, _var) in QUESTION_STATUS_META.items():
            self._status_filter.addItem(label, key)
        self._status_filter.currentIndexChanged.connect(lambda _: self.reload_questions())
        filter_row.addWidget(self._status_filter, 1)

        self._topic_filter = QComboBox()
        self._topic_filter.currentIndexChanged.connect(lambda _: self.reload_questions())
        filter_row.addWidget(self._topic_filter, 1)
        rl.addLayout(filter_row)

        # Question list
        self._q_list = QListWidget()
        self._q_list.setMaximumHeight(165)
        self._q_list.currentItemChanged.connect(self._on_question_selected)
        rl.addWidget(self._q_list)

        self._empty_q_hint = QLabel(
            "No questions match this filter yet. Click '+ New Question' or select text inside Materials → PDF Reader."
        )
        self._empty_q_hint.setObjectName("sw_hint")
        self._empty_q_hint.setWordWrap(True)
        self._empty_q_hint.setVisible(False)
        rl.addWidget(self._empty_q_hint)

        # Scrollable Detail Form
        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail_card = QFrame()
        detail_card.setObjectName("sw_inner_card")
        dl = QVBoxLayout(detail_card)
        dl.setContentsMargins(12, 12, 12, 12)
        dl.setSpacing(8)

        row1 = QHBoxLayout()
        self._qnum_edit = QLineEdit()
        self._qnum_edit.setPlaceholderText("Q# (e.g. Q61)")
        self._qnum_edit.setMaximumWidth(100)
        self._qnum_edit.textChanged.connect(self._mark_dirty)
        row1.addWidget(self._qnum_edit)

        self._qtitle_edit = QLineEdit()
        self._qtitle_edit.setPlaceholderText("Question title (e.g. Find Array Length)")
        self._qtitle_edit.textChanged.connect(self._mark_dirty)
        row1.addWidget(self._qtitle_edit, 1)

        self._qstatus_combo = QComboBox()
        for key, (label, _var) in QUESTION_STATUS_META.items():
            self._qstatus_combo.addItem(label, key)
        self._qstatus_combo.currentIndexChanged.connect(self._mark_dirty)
        row1.addWidget(self._qstatus_combo)
        dl.addLayout(row1)

        row2 = QHBoxLayout()
        self._qtopic_combo = QComboBox()
        self._qtopic_combo.currentIndexChanged.connect(self._mark_dirty)
        row2.addWidget(self._qtopic_combo, 1)

        self._qdoc_combo = QComboBox()
        self._qdoc_combo.currentIndexChanged.connect(self._mark_dirty)
        row2.addWidget(self._qdoc_combo, 1)

        row2.addWidget(QLabel("Page:"))
        self._qpage_spin = QSpinBox()
        self._qpage_spin.setRange(0, 9999)
        self._qpage_spin.setSpecialValueText("—")
        self._qpage_spin.valueChanged.connect(self._mark_dirty)
        row2.addWidget(self._qpage_spin)

        self._jump_pdf_btn = QPushButton("Open Page")
        self._jump_pdf_btn.setObjectName("sw_secondary_btn")
        self._jump_pdf_btn.clicked.connect(self._jump_to_question_pdf_page)
        row2.addWidget(self._jump_pdf_btn)
        dl.addLayout(row2)

        dl.addWidget(QLabel("Question Statement"))
        self._qstmt_edit = QTextEdit()
        self._qstmt_edit.setMaximumHeight(90)
        self._qstmt_edit.setPlaceholderText("Paste or select question text from PDF...")
        self._qstmt_edit.textChanged.connect(self._mark_dirty)
        dl.addWidget(self._qstmt_edit)

        dl.addWidget(QLabel("Personal Notes"))
        self._qnotes_edit = QTextEdit()
        self._qnotes_edit.setMaximumHeight(75)
        self._qnotes_edit.setPlaceholderText("Approach hints, edge cases, complexity...")
        self._qnotes_edit.textChanged.connect(self._mark_dirty)
        dl.addWidget(self._qnotes_edit)

        dl.addWidget(QLabel("Saved Answer / Solution"))
        self._qsol_edit = QTextEdit()
        self._qsol_edit.setMaximumHeight(95)
        self._qsol_edit.setPlaceholderText("Write final answer, derivation, or summary solution...")
        self._qsol_edit.textChanged.connect(self._mark_dirty)
        dl.addWidget(self._qsol_edit)

        # Attachments
        att_hdr = QHBoxLayout()
        att_hdr.addWidget(QLabel("Attachments"))
        att_hdr.addStretch()
        add_att_btn = QPushButton("+ Attach File")
        add_att_btn.setObjectName("sw_secondary_btn")
        add_att_btn.clicked.connect(self._add_attachment)
        open_att_btn = QPushButton("Open")
        open_att_btn.setObjectName("sw_secondary_btn")
        open_att_btn.clicked.connect(self._open_attachment)
        del_att_btn = QPushButton("Remove")
        del_att_btn.setObjectName("sw_secondary_btn")
        del_att_btn.clicked.connect(self._remove_attachment)
        att_hdr.addWidget(add_att_btn)
        att_hdr.addWidget(open_att_btn)
        att_hdr.addWidget(del_att_btn)
        dl.addLayout(att_hdr)

        self._att_list = QListWidget()
        self._att_list.setMaximumHeight(68)
        dl.addWidget(self._att_list)

        # Save + Cross-tool Actions
        act_row = QHBoxLayout()
        self._save_q_btn = QPushButton("Save Question")
        self._save_q_btn.setObjectName("sw_primary_btn")
        self._save_q_btn.clicked.connect(self.save_current_question)
        act_row.addWidget(self._save_q_btn)

        self._code_btn = QPushButton("Code Workspace")
        self._code_btn.setObjectName("sw_secondary_btn")
        self._code_btn.clicked.connect(self._emit_open_in_code)
        act_row.addWidget(self._code_btn)

        self._rough_btn = QPushButton("Rough Pad")
        self._rough_btn.setObjectName("sw_secondary_btn")
        self._rough_btn.clicked.connect(self._emit_open_in_rough)
        act_row.addWidget(self._rough_btn)

        self._mistake_btn = QPushButton("+ Mistake Note")
        self._mistake_btn.setObjectName("sw_secondary_btn")
        self._mistake_btn.clicked.connect(self._emit_send_to_mistake)
        act_row.addWidget(self._mistake_btn)

        self._del_q_btn = QPushButton("Delete")
        self._del_q_btn.setObjectName("sw_danger_btn")
        self._del_q_btn.clicked.connect(self._delete_current_question)
        act_row.addStretch()
        act_row.addWidget(self._del_q_btn)
        dl.addLayout(act_row)

        detail_scroll.setWidget(detail_card)
        rl.addWidget(detail_scroll, 1)

        splitter.addWidget(right)
        splitter.setSizes([560, 440])
        root.addWidget(splitter, 1)

        self._set_editor_enabled(False)

    @property
    def pdf_reader_widget(self) -> PdfReaderWidget:
        return self._pdf_reader

    @property
    def question_library_widget(self) -> QWidget:
        return self._question_pane

    # ─── Subject Loading & Combos ───────────────────────────────────────────

    def set_subject(self, subject_id: Optional[int]) -> None:
        if self._dirty:
            self.save_current_question()
        self._subject_id = subject_id
        self._current_question = None
        self._pdf_reader.set_subject(subject_id)
        self._refresh_topic_combos()
        self._refresh_doc_combo()
        self.reload_questions()

    def refresh_metadata(self) -> None:
        self._refresh_topic_combos()
        self._refresh_doc_combo()

    def _refresh_topic_combos(self) -> None:
        topics = self._repo.get_study_topics(self._subject_id) if self._subject_id else []
        for combo, first_label in ((self._topic_filter, "All Topics"), (self._qtopic_combo, "No Topic")):
            prev = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(first_label, None)
            for t in topics:
                combo.addItem(t.name, t.id)
            combo.setCurrentIndex(max(0, combo.findData(prev)))
            combo.blockSignals(False)

    def _refresh_doc_combo(self) -> None:
        docs = self._repo.get_study_documents(self._subject_id) if self._subject_id else []
        prev = self._qdoc_combo.currentData()
        self._qdoc_combo.blockSignals(True)
        self._qdoc_combo.clear()
        self._qdoc_combo.addItem("No Source PDF", None)
        for d in docs:
            self._qdoc_combo.addItem(d.title, d.id)
        self._qdoc_combo.setCurrentIndex(max(0, self._qdoc_combo.findData(prev)))
        self._qdoc_combo.blockSignals(False)

    def open_question(self, question_id: int) -> None:
        self.reload_questions(select_question_id=question_id)

    def open_document(self, document_id: int, page_number: int = 1) -> None:
        self._pdf_reader.reload_documents(select_doc_id=document_id)
        self._pdf_reader.go_to_page(page_number, document_id=document_id)

    # ─── Questions CRUD & Selection ─────────────────────────────────────────

    def reload_questions(self, select_question_id: Optional[int] = None) -> None:
        self._q_list.blockSignals(True)
        self._q_list.clear()
        if self._subject_id is None:
            self._q_list.blockSignals(False)
            self._set_editor_enabled(False)
            return

        topic_id = self._topic_filter.currentData()
        status = str(self._status_filter.currentData() or "all")
        self._questions = self._repo.get_study_questions(
            self._subject_id,
            topic_id=int(topic_id) if topic_id is not None else None,
            status=status,
            search=self._search_edit.text(),
        )
        target_id = select_question_id or (self._current_question.id if self._current_question else None)
        selected_row = 0 if self._questions else -1

        for idx, q in enumerate(self._questions):
            num = f"{q.question_number} · " if q.question_number else ""
            title = q.title or (q.statement[:50] + ("..." if len(q.statement) > 50 else ""))
            status_lbl = QUESTION_STATUS_META.get(q.status, (q.status, ""))[0]
            page_txt = f" [P.{q.page_number}]" if q.page_number else ""
            item = QListWidgetItem(f"{num}{title}{page_txt} ({status_lbl})")
            item.setData(Qt.ItemDataRole.UserRole, q.id)
            self._q_list.addItem(item)
            if target_id is not None and q.id == target_id:
                selected_row = idx
        self._q_list.blockSignals(False)

        if selected_row >= 0:
            self._empty_q_hint.setVisible(False)
            self._q_list.setCurrentRow(selected_row)
            qid = int(self._q_list.item(selected_row).data(Qt.ItemDataRole.UserRole))
            self._load_question(qid)
        else:
            self._current_question = None
            self._clear_editor()
            self._empty_q_hint.setVisible(True)

    def _set_editor_enabled(self, enabled: bool) -> None:
        for w in (
            self._qnum_edit, self._qtitle_edit, self._qstatus_combo,
            self._qtopic_combo, self._qdoc_combo, self._qpage_spin,
            self._jump_pdf_btn, self._qstmt_edit, self._qnotes_edit,
            self._qsol_edit, self._att_list, self._save_q_btn,
            self._code_btn, self._rough_btn, self._mistake_btn, self._del_q_btn,
        ):
            w.setEnabled(enabled)

    def _clear_editor(self) -> None:
        self._loading = True
        self._qnum_edit.clear()
        self._qtitle_edit.clear()
        self._qstatus_combo.setCurrentIndex(0)
        self._qtopic_combo.setCurrentIndex(0)
        self._qdoc_combo.setCurrentIndex(0)
        self._qpage_spin.setValue(0)
        self._qstmt_edit.clear()
        self._qnotes_edit.clear()
        self._qsol_edit.clear()
        self._att_list.clear()
        self._loading = False
        self._dirty = False
        self._set_editor_enabled(False)

    def _load_question(self, question_id: int) -> None:
        q = self._repo.get_study_question(question_id)
        if q is None:
            return
        self._loading = True
        self._current_question = q
        self._qnum_edit.setText(q.question_number)
        self._qtitle_edit.setText(q.title)
        self._qstatus_combo.setCurrentIndex(max(0, self._qstatus_combo.findData(q.status)))
        self._qtopic_combo.setCurrentIndex(max(0, self._qtopic_combo.findData(q.topic_id)))
        self._qdoc_combo.setCurrentIndex(max(0, self._qdoc_combo.findData(q.document_id)))
        self._qpage_spin.setValue(int(q.page_number or 0))
        self._qstmt_edit.setPlainText(q.statement)
        self._qnotes_edit.setPlainText(q.personal_notes)
        self._qsol_edit.setPlainText(q.saved_solution)
        self._loading = False
        self._dirty = False
        self._set_editor_enabled(True)
        self._reload_attachments()

        # Sync PDF viewer to this question's source page when linked
        if q.document_id and q.page_number:
            self._pdf_reader.go_to_page(q.page_number, document_id=q.document_id)

    def _on_question_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if self._dirty:
            self.save_current_question()
        if current is None:
            return
        qid = current.data(Qt.ItemDataRole.UserRole)
        if qid is not None:
            self._load_question(int(qid))

    def create_blank_question(self) -> Optional[StudyQuestion]:
        if self._subject_id is None:
            return None
        doc = self._pdf_reader.current_document
        page_num = self._pdf_reader.current_page if doc else None
        topic_id = self._topic_filter.currentData()
        q = StudyQuestion(
            subject_id=self._subject_id,
            topic_id=int(topic_id) if topic_id is not None else None,
            document_id=doc.id if doc else None,
            page_number=page_num,
            question_number=f"Q{len(self._questions) + 1}",
            title="New Practice Question",
            statement="Write or paste question statement...",
            status="not_started",
        )
        qid = self._repo.save_study_question(q)
        self.reload_questions(select_question_id=qid)
        self.question_created_from_pdf.emit(qid)
        self.data_updated.emit()
        self._qtitle_edit.setFocus()
        self._qtitle_edit.selectAll()
        return q

    def _create_question_from_pdf(self, selected_text: str, doc_id: int, page_num: int) -> None:
        if self._subject_id is None:
            return
        stmt = selected_text.strip() or f"Question from PDF Page {page_num}"
        first_line = stmt.splitlines()[0][:60]
        q = StudyQuestion(
            subject_id=self._subject_id,
            topic_id=self._topic_filter.currentData(),
            document_id=doc_id or None,
            page_number=page_num or 1,
            question_number=f"Q{len(self._questions) + 1}",
            title=first_line,
            statement=stmt,
            status="practicing",
        )
        qid = self._repo.save_study_question(q)
        self.reload_questions(select_question_id=qid)
        self.question_created_from_pdf.emit(qid)
        self.data_updated.emit()

    def _review_detected_questions(self, document_id: int, detected: list) -> None:
        if self._subject_id is None or not detected:
            return
        from ui.pages.study_workspace.question_import_dialog import QuestionImportDialog

        all_q = self._repo.get_study_questions(self._subject_id)
        existing = [q.statement for q in all_q]
        by_number = {q.question_number: q for q in all_q if q.document_id == document_id and q.question_number}
        topics = self._repo.get_study_topics(self._subject_id)
        doc = self._repo.get_study_document(document_id) if document_id else None
        dlg = QuestionImportDialog(
            detected,
            existing,
            topics,
            document_title=doc.title if doc else "",
            default_topic_id=self._topic_filter.currentData(),
            parent=self,
            existing_by_number=by_number,
        )
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        self.import_detected_questions(document_id, dlg.selected_questions(), dlg.selected_topic_id())

    def import_detected_questions(self, document_id: Optional[int], detected: list, topic_id: Optional[int] = None) -> list[int]:
        """Save detected questions for the current subject; returns the new question ids."""
        if self._subject_id is None or not detected:
            return []
        from ui.pages.study_workspace.question_import_dialog import build_questions_from_detected

        existing = {
            q.question_number: q
            for q in self._repo.get_study_questions(self._subject_id)
            if document_id and q.document_id == document_id and q.question_number
        }
        ids = []
        for q in build_questions_from_detected(detected, self._subject_id, document_id, topic_id):
            old = existing.get(q.question_number)
            if old is not None:
                # Refresh text only; keep status, notes, attempts and topic.
                old.title = q.title
                old.statement = q.statement
                old.page_number = q.page_number
                ids.append(self._repo.save_study_question(old))
            else:
                ids.append(self._repo.save_study_question(q))
        if ids:
            self.reload_questions(select_question_id=ids[0])
            self.questions_imported.emit(len(ids), ids[0])
            self.data_updated.emit()
        return ids

    def _mark_dirty(self, *_args) -> None:
        if not self._loading and self._current_question is not None:
            self._dirty = True

    def save_current_question(self) -> None:
        if self._current_question is None:
            return
        self._current_question.question_number = self._qnum_edit.text().strip()
        self._current_question.title = self._qtitle_edit.text().strip()
        self._current_question.status = str(self._qstatus_combo.currentData() or "not_started")
        self._current_question.topic_id = self._qtopic_combo.currentData()
        self._current_question.document_id = self._qdoc_combo.currentData()
        pg = self._qpage_spin.value()
        self._current_question.page_number = pg if pg > 0 else None
        self._current_question.statement = self._qstmt_edit.toPlainText().strip() or self._current_question.title or "Question"
        self._current_question.personal_notes = self._qnotes_edit.toPlainText()
        self._current_question.saved_solution = self._qsol_edit.toPlainText()
        self._repo.save_study_question(self._current_question)
        self._dirty = False
        self.reload_questions(select_question_id=self._current_question.id)
        self.data_updated.emit()

    def _delete_current_question(self) -> None:
        if self._current_question is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete Question?",
            f"Delete question '{self._current_question.question_number or self._current_question.title}'?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        qid = self._current_question.id
        self._dirty = False
        self._current_question = None
        if qid is not None:
            self._repo.delete_study_question(qid)
        self.reload_questions()
        self.data_updated.emit()

    def _jump_to_question_pdf_page(self) -> None:
        doc_id = self._qdoc_combo.currentData()
        pg = self._qpage_spin.value()
        if doc_id:
            target_pg = max(1, pg)
            self._pdf_reader.go_to_page(target_pg, document_id=int(doc_id))
            self.open_pdf_requested.emit(int(doc_id), target_pg)

    # ─── Attachments & Cross-Links ──────────────────────────────────────────

    def _reload_attachments(self) -> None:
        self._att_list.clear()
        if self._current_question is None:
            return
        for att in self._repo.get_question_attachments(self._current_question.id):
            item = QListWidgetItem(f"📎 {att.filename}")
            item.setData(Qt.ItemDataRole.UserRole, (att.id, att.stored_rel_path))
            self._att_list.addItem(item)

    def _add_attachment(self) -> None:
        if self._current_question is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(self, "Attach File to Question")
        if not file_path:
            return
        try:
            self._repo.add_question_attachment(self._current_question.id, Path(file_path))
            self._reload_attachments()
        except Exception as exc:
            QMessageBox.warning(self, "Attachment Failed", str(exc))

    def _open_attachment(self) -> None:
        item = self._att_list.currentItem()
        if not item:
            return
        _aid, rel = item.data(Qt.ItemDataRole.UserRole)
        path = self._repo.study_storage.resolve(rel)
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _remove_attachment(self) -> None:
        item = self._att_list.currentItem()
        if not item:
            return
        aid, _rel = item.data(Qt.ItemDataRole.UserRole)
        self._repo.delete_question_attachment(int(aid))
        self._reload_attachments()

    def _emit_open_in_code(self) -> None:
        if self._current_question and self._current_question.id:
            if self._dirty:
                self.save_current_question()
            self.open_in_code_requested.emit(int(self._current_question.id))

    def _emit_open_in_rough(self) -> None:
        if self._current_question and self._current_question.id:
            if self._dirty:
                self.save_current_question()
            self.open_in_rough_requested.emit(int(self._current_question.id))

    def _emit_send_to_mistake(self) -> None:
        if self._current_question and self._current_question.id:
            if self._dirty:
                self.save_current_question()
            self.send_to_mistake_requested.emit(int(self._current_question.id))

    def cleanup_handles(self) -> None:
        self._pdf_reader.close_document_handles()

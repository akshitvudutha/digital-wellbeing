"""PPS & Programming Practice Workspace supporting external VS Code workflows and versioned code attempts."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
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
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyCodeAttempt, StudyQuestion, StudyTopic
from database.repository import Repository
from ui.pages.study_workspace._style import QUESTION_STATUS_META
from ui.widgets.code_editor import CodeEditorWidget
from ui.widgets.flow_layout import FlowLayout
from utils.code_formatter import detect_language_from_filename, format_c_code


class CodingWorkspacePanel(QWidget):
    """Topic -> Question -> Versioned Code Attempts (`.c`, syntax highlighted, copy/download/mark working)."""

    open_pdf_requested = Signal(int, int)  # document_id, page_number
    data_updated = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._current_topic_id: Optional[int] = None
        self._current_question: Optional[StudyQuestion] = None
        self._current_attempt: Optional[StudyCodeAttempt] = None
        self._pending_source = "pasted"
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Column 1: Topics & Questions browser
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 8, 0)
        ll.setSpacing(8)

        t_hdr = QHBoxLayout()
        t_lbl = QLabel("Topics")
        t_lbl.setObjectName("sw_section_title")
        t_hdr.addWidget(t_lbl)
        t_hdr.addStretch()
        add_topic_btn = QPushButton("+ Topic")
        add_topic_btn.setObjectName("sw_secondary_btn")
        add_topic_btn.clicked.connect(self._add_topic)
        t_hdr.addWidget(add_topic_btn)
        ll.addLayout(t_hdr)

        self._topic_list = QListWidget()
        self._topic_list.setMaximumHeight(210)
        self._topic_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._topic_list.setMinimumWidth(130)
        self._topic_list.currentItemChanged.connect(self._on_topic_selected)
        ll.addWidget(self._topic_list)

        q_hdr = QHBoxLayout()
        q_lbl = QLabel("Coding Questions")
        q_lbl.setObjectName("sw_section_title")
        q_lbl.setWordWrap(True)
        q_hdr.addWidget(q_lbl, 1)
        add_q_btn = QPushButton("+ Question")
        add_q_btn.setToolTip("Add a coding question to this topic")
        add_q_btn.setObjectName("sw_primary_btn")
        add_q_btn.clicked.connect(self.create_coding_question)
        q_hdr.addWidget(add_q_btn)
        ll.addLayout(q_hdr)

        self._q_list = QListWidget()
        self._q_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._q_list.setMinimumWidth(130)
        self._q_list.currentItemChanged.connect(self._on_question_selected)
        ll.addWidget(self._q_list, 1)

        splitter.addWidget(left)

        # Column 2: Question Context + VS Code-Ready Code Attempts
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        rl.setSpacing(10)

        # Question header card
        q_card = QFrame()
        q_card.setObjectName("sw_inner_card")
        ql = QVBoxLayout(q_card)
        ql.setContentsMargins(14, 12, 14, 12)
        ql.setSpacing(6)

        q_top = QHBoxLayout()
        self._q_title_lbl = QLabel("Select a coding question or create one")
        self._q_title_lbl.setObjectName("sw_section_title")
        self._q_title_lbl.setWordWrap(True)
        q_top.addWidget(self._q_title_lbl, 1)

        self._pdf_ref_btn = QPushButton("Open PDF Ref")
        self._pdf_ref_btn.setObjectName("sw_secondary_btn")
        self._pdf_ref_btn.clicked.connect(self._open_pdf_ref)
        self._pdf_ref_btn.setVisible(False)
        q_top.addWidget(self._pdf_ref_btn)

        self._status_combo = QComboBox()
        for key, (label, _var) in QUESTION_STATUS_META.items():
            self._status_combo.addItem(label, key)
        self._status_combo.currentIndexChanged.connect(self._on_status_changed)
        q_top.addWidget(self._status_combo)
        ql.addLayout(q_top)

        self._q_stmt_lbl = QLabel("")
        self._q_stmt_lbl.setWordWrap(True)
        self._q_stmt_lbl.setObjectName("sw_hint")
        ql.addWidget(self._q_stmt_lbl)

        notes_row = QHBoxLayout()
        self._notes_edit = QLineEdit()
        self._notes_edit.setPlaceholderText("Personal notes & constraints (e.g. Time O(n), tested in VS Code)...")
        notes_row.addWidget(self._notes_edit, 1)
        save_notes_btn = QPushButton("Save Notes")
        save_notes_btn.setObjectName("sw_secondary_btn")
        save_notes_btn.clicked.connect(self._save_question_notes)
        notes_row.addWidget(save_notes_btn)
        ql.addLayout(notes_row)
        rl.addWidget(q_card)

        # Code toolbar: wraps on narrow windows instead of forcing the page wider.
        code_bar = FlowLayout(hSpacing=4, vSpacing=4)

        self._filename_edit = QLineEdit("solution.c")
        self._filename_edit.setMaximumWidth(120)
        self._filename_edit.setMinimumWidth(70)
        self._filename_edit.textChanged.connect(self._sync_language_from_filename)
        code_bar.addWidget(self._filename_edit)

        self._lang_combo = QComboBox()
        self._lang_combo.setMinimumWidth(68)
        for label, code in [("C (.c)", "c"), ("C++ (.cpp)", "cpp"), ("Python (.py)", "python"), ("Plain Text", "text")]:
            self._lang_combo.addItem(label, code)
        self._lang_combo.currentIndexChanged.connect(
            lambda _: self._editor.set_language(str(self._lang_combo.currentData() or "c"))
        )
        code_bar.addWidget(self._lang_combo)

        upload_btn = QPushButton("Upload .c")
        upload_btn.setObjectName("sw_tool_btn")
        upload_btn.clicked.connect(self._upload_code_file)
        code_bar.addWidget(upload_btn)

        format_btn = QPushButton("Format")
        format_btn.setObjectName("sw_tool_btn")
        format_btn.clicked.connect(self._format_current_code)
        code_bar.addWidget(format_btn)

        copy_btn = QPushButton("Copy")
        copy_btn.setObjectName("sw_tool_btn")
        copy_btn.clicked.connect(self.copy_code)
        code_bar.addWidget(copy_btn)

        dl_btn = QPushButton("Download")
        dl_btn.setObjectName("sw_tool_btn")
        dl_btn.clicked.connect(self._download_code_file)
        code_bar.addWidget(dl_btn)
        rl.addLayout(code_bar)

        # Editor + Attempts history split
        body_split = QSplitter(Qt.Orientation.Horizontal)

        editor_box = QWidget()
        el = QVBoxLayout(editor_box)
        el.setContentsMargins(0, 0, 6, 0)
        el.setSpacing(6)

        self._editor = CodeEditorWidget(language="c")
        self._editor.setPlaceholderText(
            "// Write code in VS Code and paste or upload your .c file here...\n"
            "#include <stdio.h>\n"
        )
        el.addWidget(self._editor, 1)

        # The note gets its own full-width line so the save buttons never
        # squeeze it (or force the editor column wider) on small windows.
        self._attempt_notes = QLineEdit()
        self._attempt_notes.setMinimumWidth(70)
        self._attempt_notes.setPlaceholderText("Attempt note (e.g. 'Fixed off-by-one loop bound')...")
        el.addWidget(self._attempt_notes)

        save_row = FlowLayout(hSpacing=6, vSpacing=6)

        self._save_attempt_btn = QPushButton("Save Attempt")
        self._save_attempt_btn.setObjectName("sw_primary_btn")
        self._save_attempt_btn.clicked.connect(lambda: self.save_new_attempt(mark_final=False))
        save_row.addWidget(self._save_attempt_btn)

        self._save_working_btn = QPushButton("Save Final ★")
        self._save_working_btn.setObjectName("sw_secondary_btn")
        self._save_working_btn.clicked.connect(lambda: self.save_new_attempt(mark_final=True))
        save_row.addWidget(self._save_working_btn)
        el.addLayout(save_row)

        body_split.addWidget(editor_box)

        # Saved Attempts History column
        hist_box = QFrame()
        hist_box.setObjectName("sw_inner_card")
        hl = QVBoxLayout(hist_box)
        hl.setContentsMargins(10, 10, 10, 10)
        hl.setSpacing(6)

        attempts_title = QLabel("Saved Attempts")
        attempts_title.setWordWrap(True)
        hl.addWidget(attempts_title)
        self._attempts_list = QListWidget()
        self._attempts_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._attempts_list.setMinimumWidth(115)
        self._attempts_list.currentItemChanged.connect(self._on_attempt_selected)
        hl.addWidget(self._attempts_list, 1)

        self._mark_final_btn = QPushButton("★ Mark Final")
        self._mark_final_btn.setToolTip("Mark the selected attempt as your final working solution")
        self._mark_final_btn.setObjectName("sw_secondary_btn")
        self._mark_final_btn.clicked.connect(self._mark_selected_attempt_final)
        hl.addWidget(self._mark_final_btn)

        del_att_btn = QPushButton("Delete")
        del_att_btn.setToolTip("Delete the selected attempt")
        del_att_btn.setObjectName("sw_danger_btn")
        del_att_btn.clicked.connect(self._delete_selected_attempt)
        hl.addWidget(del_att_btn)

        body_split.addWidget(hist_box)
        body_split.setSizes([380, 180])
        rl.addWidget(body_split, 1)

        splitter.addWidget(right)
        splitter.setSizes([195, 545])
        root.addWidget(splitter, 1)

        self._set_workspace_enabled(False)

    def set_subject(self, subject_id: Optional[int], select_question_id: Optional[int] = None) -> None:
        self._subject_id = subject_id
        self._current_question = None
        self._current_attempt = None
        self.reload_topics(select_question_id=select_question_id)

    def open_question(self, question_id: int) -> None:
        q = self._repo.get_study_question(question_id)
        if q is None:
            return
        self._current_topic_id = q.topic_id
        self.reload_topics(select_question_id=question_id)

    def reload_topics(self, select_question_id: Optional[int] = None) -> None:
        self._topic_list.blockSignals(True)
        self._topic_list.clear()
        all_item = QListWidgetItem("All Topics")
        all_item.setData(Qt.ItemDataRole.UserRole, None)
        self._topic_list.addItem(all_item)

        target_row = 0
        if self._subject_id is not None:
            topics = self._repo.get_study_topics(self._subject_id)
            for idx, t in enumerate(topics, start=1):
                item = QListWidgetItem(t.name)
                item.setData(Qt.ItemDataRole.UserRole, t.id)
                self._topic_list.addItem(item)
                if self._current_topic_id is not None and t.id == self._current_topic_id:
                    target_row = idx
        self._topic_list.blockSignals(False)
        self._topic_list.setCurrentRow(target_row)
        self.reload_questions(select_question_id=select_question_id)

    def _on_topic_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        self._current_topic_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.reload_questions()

    def reload_questions(self, select_question_id: Optional[int] = None) -> None:
        self._q_list.blockSignals(True)
        self._q_list.clear()
        if self._subject_id is None:
            self._q_list.blockSignals(False)
            self._set_workspace_enabled(False)
            return

        questions = self._repo.get_study_questions(
            self._subject_id,
            topic_id=int(self._current_topic_id) if self._current_topic_id is not None else None,
        )
        target_id = select_question_id or (self._current_question.id if self._current_question else None)
        sel_row = 0 if questions else -1

        for idx, q in enumerate(questions):
            num = f"{q.question_number} · " if q.question_number else ""
            title = q.title or q.statement[:45]
            mark = "✓ " if q.status == "completed" else ""
            item = QListWidgetItem(f"{mark}{num}{title}")
            item.setData(Qt.ItemDataRole.UserRole, q.id)
            self._q_list.addItem(item)
            if target_id is not None and q.id == target_id:
                sel_row = idx
        self._q_list.blockSignals(False)

        if sel_row >= 0:
            self._q_list.setCurrentRow(sel_row)
            self._load_question(int(self._q_list.item(sel_row).data(Qt.ItemDataRole.UserRole)))
        else:
            self._current_question = None
            self._set_workspace_enabled(False)
            self._q_title_lbl.setText("No coding questions in this topic yet — click '+ Question'")
            self._q_stmt_lbl.setText("")
            self._attempts_list.clear()
            self._editor.clear()

    def _set_workspace_enabled(self, enabled: bool) -> None:
        for w in (
            self._status_combo, self._notes_edit, self._filename_edit,
            self._lang_combo, self._editor, self._attempt_notes,
            self._save_attempt_btn, self._save_working_btn,
            self._attempts_list, self._mark_final_btn,
        ):
            w.setEnabled(enabled)

    def _on_question_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        if item is None:
            return
        qid = item.data(Qt.ItemDataRole.UserRole)
        if qid is not None:
            self._load_question(int(qid))

    def _load_question(self, question_id: int) -> None:
        q = self._repo.get_study_question(question_id)
        if q is None:
            return
        self._current_question = q
        self._set_workspace_enabled(True)

        prefix = f"{q.question_number} — " if q.question_number else ""
        self._q_title_lbl.setText(f"{prefix}{q.title or 'Coding Problem'}")
        self._q_stmt_lbl.setText(q.statement)
        self._notes_edit.setText(q.personal_notes)

        self._status_combo.blockSignals(True)
        self._status_combo.setCurrentIndex(max(0, self._status_combo.findData(q.status)))
        self._status_combo.blockSignals(False)

        if q.document_id and q.page_number:
            self._pdf_ref_btn.setText(f"Open PDF P.{q.page_number}")
            self._pdf_ref_btn.setVisible(True)
        else:
            self._pdf_ref_btn.setVisible(False)

        self._reload_attempts()

    def _reload_attempts(self, select_attempt_id: Optional[int] = None) -> None:
        self._attempts_list.blockSignals(True)
        self._attempts_list.clear()
        if self._current_question is None or self._current_question.id is None:
            self._attempts_list.blockSignals(False)
            return

        attempts = self._repo.get_code_attempts(self._current_question.id)
        sel_row = 0 if attempts else -1
        for idx, att in enumerate(attempts):
            star = "★ FINAL · " if att.is_final_working else ""
            ts = att.created_at.strftime("%d %b %H:%M") if att.created_at else ""
            note = f" — {att.notes}" if att.notes else ""
            item = QListWidgetItem(f"{star}Attempt #{att.attempt_number} ({att.filename}) [{att.source}] {ts}{note}")
            item.setData(Qt.ItemDataRole.UserRole, att)
            self._attempts_list.addItem(item)
            if select_attempt_id and att.id == select_attempt_id:
                sel_row = idx
        self._attempts_list.blockSignals(False)

        if sel_row >= 0:
            self._attempts_list.setCurrentRow(sel_row)
            self._load_attempt(self._attempts_list.item(sel_row).data(Qt.ItemDataRole.UserRole))
        else:
            self._current_attempt = None
            qnum = (self._current_question.question_number or "solution").lower().replace(" ", "_")
            self._filename_edit.setText(f"{qnum}.c")
            self._editor.clear()
            self._attempt_notes.clear()

    def _on_attempt_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        if item is not None:
            att = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(att, StudyCodeAttempt):
                self._load_attempt(att)

    def _load_attempt(self, att: StudyCodeAttempt) -> None:
        self._current_attempt = att
        self._filename_edit.setText(att.filename)
        idx = self._lang_combo.findData(att.language)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._editor.set_language(att.language)
        self._editor.setPlainText(att.code_content)
        self._attempt_notes.setText(att.notes)

    # ─── Actions ─────────────────────────────────────────────────────────────

    def _add_topic(self) -> None:
        if self._subject_id is None:
            return
        name, ok = QInputDialog.getText(self, "New Topic", "Topic name (e.g. Recursion, Structures):")
        if not ok or not name.strip():
            return
        try:
            topic = StudyTopic(subject_id=self._subject_id, unit_name="Core Practice", name=name.strip())
            tid = self._repo.save_study_topic(topic)
            self._current_topic_id = tid
            self.reload_topics()
            self.data_updated.emit()
        except Exception as exc:
            QMessageBox.warning(self, "Could not add topic", str(exc))

    def create_coding_question(self) -> Optional[StudyQuestion]:
        if self._subject_id is None:
            return None
        qnum, ok1 = QInputDialog.getText(self, "New Coding Question", "Question number (e.g. Q61):", text="Q1")
        if not ok1:
            return None
        title, ok2 = QInputDialog.getText(self, "New Coding Question", "Problem title (e.g. Find Array Length):")
        if not ok2 or not title.strip():
            return None
        stmt, ok3 = QInputDialog.getMultiLineText(
            self, "New Coding Question", "Problem statement:", text=title.strip()
        )
        if not ok3:
            stmt = title.strip()
        q = StudyQuestion(
            subject_id=self._subject_id,
            topic_id=int(self._current_topic_id) if self._current_topic_id is not None else None,
            question_number=qnum.strip(),
            title=title.strip(),
            statement=stmt.strip() or title.strip(),
            status="practicing",
        )
        qid = self._repo.save_study_question(q)
        self.reload_questions(select_question_id=qid)
        self.data_updated.emit()
        return q

    def save_new_attempt(self, mark_final: bool = False, source: Optional[str] = None) -> Optional[StudyCodeAttempt]:
        if self._current_question is None or self._current_question.id is None:
            return None
        code = self._editor.toPlainText()
        if not code.strip():
            QMessageBox.information(self, "Empty Code", "Paste or upload your source code before saving an attempt.")
            return None
        fname = self._filename_edit.text().strip() or "solution.c"
        lang = str(self._lang_combo.currentData() or detect_language_from_filename(fname))
        att = StudyCodeAttempt(
            question_id=self._current_question.id,
            language=lang,
            filename=fname,
            code_content=code,
            notes=self._attempt_notes.text().strip(),
            is_final_working=mark_final,
            source=source or self._pending_source,
        )
        aid = self._repo.save_code_attempt(att)
        self._pending_source = "pasted"
        if mark_final and self._current_question.status != "completed":
            self._repo.set_study_question_status(self._current_question.id, "completed")
            self._current_question.status = "completed"
            self._status_combo.blockSignals(True)
            self._status_combo.setCurrentIndex(max(0, self._status_combo.findData("completed")))
            self._status_combo.blockSignals(False)
        self._reload_attempts(select_attempt_id=aid)
        self.data_updated.emit()
        return att

    def _upload_code_file(self) -> None:
        if self._current_question is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Upload Source File",
            "",
            "C / Code Files (*.c *.cpp *.h *.py *.txt);;All Files (*.*)",
        )
        if not file_path:
            return
        self.load_code_from_path(Path(file_path))

    def load_code_from_path(self, path: Path) -> None:
        try:
            content = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            QMessageBox.warning(self, "Read Failed", f"Could not read file:\n{exc}")
            return
        self._filename_edit.setText(Path(path).name)
        lang = detect_language_from_filename(Path(path).name)
        idx = self._lang_combo.findData(lang)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._editor.set_language(lang)
        self._editor.setPlainText(content)
        self._pending_source = "uploaded"

    def _download_code_file(self) -> None:
        code = self._editor.toPlainText()
        if not code.strip():
            return
        default_name = self._filename_edit.text().strip() or "solution.c"
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Download Source File",
            default_name,
            "C Source (*.c);;C++ (*.cpp);;Python (*.py);;Text (*.txt);;All Files (*.*)",
        )
        if not save_path:
            return
        Path(save_path).write_text(code, encoding="utf-8")

    def copy_code(self) -> None:
        code = self._editor.toPlainText()
        if code:
            cb = QApplication.clipboard()
            if cb:
                cb.setText(code)

    def _format_current_code(self) -> None:
        lang = str(self._lang_combo.currentData() or "c")
        if lang in ("c", "cpp"):
            formatted = format_c_code(self._editor.toPlainText())
            self._editor.setPlainText(formatted)

    def _mark_selected_attempt_final(self) -> None:
        if self._current_attempt is None or self._current_attempt.id is None:
            return
        self._repo.mark_code_attempt_final_working(self._current_attempt.id)
        self._reload_attempts(select_attempt_id=self._current_attempt.id)
        self.data_updated.emit()

    def _delete_selected_attempt(self) -> None:
        if self._current_attempt is None or self._current_attempt.id is None:
            return
        self._repo.delete_code_attempt(self._current_attempt.id)
        self._current_attempt = None
        self._reload_attempts()
        self.data_updated.emit()

    def _on_status_changed(self, _index: int) -> None:
        if self._current_question is None or self._current_question.id is None:
            return
        new_status = str(self._status_combo.currentData() or "not_started")
        self._repo.set_study_question_status(self._current_question.id, new_status)
        self._current_question.status = new_status
        self.reload_questions(select_question_id=self._current_question.id)
        self.data_updated.emit()

    def _save_question_notes(self) -> None:
        if self._current_question is None:
            return
        self._current_question.personal_notes = self._notes_edit.text()
        self._repo.save_study_question(self._current_question)
        self.data_updated.emit()

    def _open_pdf_ref(self) -> None:
        if self._current_question and self._current_question.document_id:
            self.open_pdf_requested.emit(
                int(self._current_question.document_id),
                int(self._current_question.page_number or 1),
            )

    def _sync_language_from_filename(self, name: str) -> None:
        lang = detect_language_from_filename(name)
        idx = self._lang_combo.findData(lang)
        if idx >= 0 and idx != self._lang_combo.currentIndex():
            self._lang_combo.setCurrentIndex(idx)

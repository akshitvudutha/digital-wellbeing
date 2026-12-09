"""Subject-wise Markdown/Rich Notes panel with search, topic linking, preview & autosave."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyNote
from database.repository import Repository


class SubjectNotesPanel(QWidget):
    """Master-detail subject notes workspace with markdown preview & debounced autosave."""

    notes_changed = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._current_note: Optional[StudyNote] = None
        self._dirty = False

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(600)
        self._autosave_timer.timeout.connect(self.save_current_note)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Pane: Search + Topic filter + Notes list
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 8, 0)
        ll.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("Subject Notes"))
        hdr.addStretch()
        new_btn = QPushButton("+ New Note")
        new_btn.setObjectName("sw_primary_btn")
        new_btn.clicked.connect(self.create_new_note)
        hdr.addWidget(new_btn)
        ll.addLayout(hdr)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search notes...")
        self._search_edit.setMinimumWidth(80)
        self._search_edit.textChanged.connect(lambda _: self.reload_notes())
        ll.addWidget(self._search_edit)

        self._filter_topic = QComboBox()
        self._filter_topic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._filter_topic.setMinimumWidth(80)
        self._filter_topic.currentIndexChanged.connect(lambda _: self.reload_notes())
        ll.addWidget(self._filter_topic)

        self._notes_list = QListWidget()
        self._notes_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._notes_list.setMinimumWidth(120)
        self._notes_list.currentItemChanged.connect(self._on_note_selected)
        ll.addWidget(self._notes_list, 1)

        splitter.addWidget(left)

        # Right Pane: Note Editor + Formatting Toolbar + Markdown Preview
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        rl.setSpacing(8)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Note title...")
        self._title_edit.setMinimumWidth(70)
        self._title_edit.textChanged.connect(self._mark_dirty)
        meta_row.addWidget(self._title_edit, 2)

        self._note_topic = QComboBox()
        self._note_topic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._note_topic.setMinimumWidth(60)
        self._note_topic.currentIndexChanged.connect(self._mark_dirty)
        meta_row.addWidget(self._note_topic, 1)

        self._pin_cb = QCheckBox("Pin")
        self._pin_cb.toggled.connect(self._mark_dirty)
        meta_row.addWidget(self._pin_cb)
        rl.addLayout(meta_row)

        # Markdown formatting toolbar
        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(4)
        for lbl, prefix, suffix in [
            ("H1", "# ", ""),
            ("H2", "## ", ""),
            ("B", "**", "**"),
            ("I", "*", "*"),
            ("Code", "`", "`"),
            ("List", "- ", ""),
        ]:
            b = QPushButton(lbl)
            b.setObjectName("sw_tool_btn")
            b.setMinimumWidth(32)
            b.setMaximumWidth(54)
            b.clicked.connect(lambda _c=False, p=prefix, s=suffix: self._wrap_selection(p, s))
            fmt_row.addWidget(b)
        fmt_row.addStretch()
        rl.addLayout(fmt_row)

        self._editor = QTextEdit()
        self._editor.setPlaceholderText(
            "Write structured study notes in Markdown (headings, formulas, code blocks, checklists)..."
        )
        self._editor.textChanged.connect(self._mark_dirty)
        rl.addWidget(self._editor, 1)

        self._preview = QTextBrowser()
        self._preview.setVisible(False)
        rl.addWidget(self._preview, 1)

        footer = QHBoxLayout()
        footer.setSpacing(6)
        self._status_lbl = QLabel("All changes saved")
        self._status_lbl.setObjectName("sw_hint")
        # Long status text wraps instead of forcing the editor column wider.
        self._status_lbl.setWordWrap(True)
        self._stats_lbl = QLabel("0 words")
        self._stats_lbl.setObjectName("sw_hint")
        self._preview_btn = QPushButton("Preview")
        self._preview_btn.setObjectName("sw_tool_btn")
        self._preview_btn.setMinimumWidth(52)
        self._preview_btn.setCheckable(True)
        self._preview_btn.toggled.connect(self._toggle_preview)
        self._save_btn = QPushButton("Save")
        self._save_btn.setObjectName("sw_tool_btn")
        self._save_btn.setMinimumWidth(46)
        self._save_btn.clicked.connect(self.save_current_note)
        self._del_btn = QPushButton("Delete")
        self._del_btn.setObjectName("sw_danger_btn")
        self._del_btn.setMinimumWidth(48)
        self._del_btn.clicked.connect(self._delete_current_note)
        footer.addWidget(self._status_lbl, 1)
        footer.addWidget(self._stats_lbl)
        footer.addWidget(self._preview_btn)
        footer.addWidget(self._save_btn)
        footer.addWidget(self._del_btn)
        rl.addLayout(footer)

        splitter.addWidget(right)
        splitter.setSizes([210, 530])
        root.addWidget(splitter, 1)

    def set_subject(self, subject_id: Optional[int]) -> None:
        if self._dirty:
            self.save_current_note()
        self._subject_id = subject_id
        self._current_note = None
        self._reload_topic_combos()
        self.reload_notes()

    def _reload_topic_combos(self) -> None:
        topics = self._repo.get_study_topics(self._subject_id) if self._subject_id else []
        for combo, default_label in (
            (self._filter_topic, "All Topics"),
            (self._note_topic, "General (No Topic)"),
        ):
            prev = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(default_label, None)
            for t in topics:
                combo.addItem(t.name, t.id)
            idx = combo.findData(prev)
            combo.setCurrentIndex(max(0, idx))
            combo.blockSignals(False)

    def reload_notes(self, select_note_id: Optional[int] = None) -> None:
        self._notes_list.blockSignals(True)
        self._notes_list.clear()
        if self._subject_id is None:
            self._notes_list.blockSignals(False)
            self._set_editor_enabled(False)
            return

        topic_id = self._filter_topic.currentData()
        notes = self._repo.get_study_notes(
            self._subject_id,
            topic_id=int(topic_id) if topic_id is not None else None,
            search=self._search_edit.text(),
        )
        target = select_note_id or (self._current_note.id if self._current_note else None)
        selected_row = 0 if notes else -1

        for i, note in enumerate(notes):
            pin_prefix = "📌 " if note.is_pinned else ""
            item = QListWidgetItem(f"{pin_prefix}{note.title}")
            item.setData(Qt.ItemDataRole.UserRole, note.id)
            self._notes_list.addItem(item)
            if target is not None and note.id == target:
                selected_row = i
        self._notes_list.blockSignals(False)

        if selected_row >= 0:
            self._notes_list.setCurrentRow(selected_row)
            self._load_note_by_id(int(self._notes_list.item(selected_row).data(Qt.ItemDataRole.UserRole)))
        else:
            self._current_note = None
            self._clear_editor()

    def _set_editor_enabled(self, enabled: bool) -> None:
        for w in (self._title_edit, self._note_topic, self._pin_cb, self._editor, self._save_btn, self._del_btn):
            w.setEnabled(enabled)

    def _clear_editor(self) -> None:
        self._autosave_timer.stop()
        self._dirty = False
        for w in (self._title_edit, self._note_topic, self._pin_cb, self._editor):
            w.blockSignals(True)
        self._title_edit.clear()
        self._note_topic.setCurrentIndex(0)
        self._pin_cb.setChecked(False)
        self._editor.clear()
        self._preview.clear()
        for w in (self._title_edit, self._note_topic, self._pin_cb, self._editor):
            w.blockSignals(False)
        self._stats_lbl.setText("0 words")
        self._status_lbl.setText("Create a note or select one on the left.")
        self._set_editor_enabled(False)

    def _load_note_by_id(self, note_id: int) -> None:
        note = self._repo.get_study_note(note_id)
        if note is None:
            return
        self._autosave_timer.stop()
        self._current_note = note
        self._dirty = False

        for w in (self._title_edit, self._note_topic, self._pin_cb, self._editor):
            w.blockSignals(True)
        self._title_edit.setText(note.title)
        idx = self._note_topic.findData(note.topic_id)
        self._note_topic.setCurrentIndex(max(0, idx))
        self._pin_cb.setChecked(note.is_pinned)
        self._editor.setPlainText(note.content)
        for w in (self._title_edit, self._note_topic, self._pin_cb, self._editor):
            w.blockSignals(False)

        self._set_editor_enabled(True)
        self._update_word_count()
        if self._preview_btn.isChecked():
            self._preview.setMarkdown(note.content)
        self._status_lbl.setText("Saved")

    def _on_note_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if self._dirty:
            self.save_current_note()
        if current is None:
            return
        nid = current.data(Qt.ItemDataRole.UserRole)
        if nid is not None:
            self._load_note_by_id(int(nid))

    def create_new_note(self) -> Optional[StudyNote]:
        if self._subject_id is None:
            return None
        if self._dirty:
            self.save_current_note()
        topic_id = self._filter_topic.currentData()
        note = StudyNote(
            subject_id=self._subject_id,
            topic_id=int(topic_id) if topic_id is not None else None,
            title="New Study Note",
            content="",
        )
        nid = self._repo.save_study_note(note)
        self.reload_notes(select_note_id=nid)
        self.notes_changed.emit()
        self._title_edit.setFocus()
        self._title_edit.selectAll()
        return note

    def _mark_dirty(self, *_args) -> None:
        if self._current_note is None:
            return
        self._dirty = True
        self._status_lbl.setText("Saving...")
        self._update_word_count()
        if self._preview_btn.isChecked():
            self._preview.setMarkdown(self._editor.toPlainText())
        self._autosave_timer.start()

    def _update_word_count(self) -> None:
        txt = self._editor.toPlainText().strip()
        words = len(txt.split()) if txt else 0
        self._stats_lbl.setText(f"{words} words · {len(txt)} chars")

    def save_current_note(self) -> None:
        self._autosave_timer.stop()
        if self._current_note is None:
            return
        self._current_note.title = self._title_edit.text().strip() or "Untitled Note"
        self._current_note.topic_id = self._note_topic.currentData()
        self._current_note.is_pinned = self._pin_cb.isChecked()
        self._current_note.content = self._editor.toPlainText()
        self._repo.save_study_note(self._current_note)
        self._dirty = False
        self._status_lbl.setText("All changes saved")
        self.notes_changed.emit()

        # Update list item label without losing cursor
        cur_item = self._notes_list.currentItem()
        if cur_item and cur_item.data(Qt.ItemDataRole.UserRole) == self._current_note.id:
            pin_prefix = "📌 " if self._current_note.is_pinned else ""
            cur_item.setText(f"{pin_prefix}{self._current_note.title}")

    def _delete_current_note(self) -> None:
        if self._current_note is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete Note?",
            f"Delete '{self._current_note.title}' permanently?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        nid = self._current_note.id
        self._dirty = False
        self._autosave_timer.stop()
        if nid is not None:
            self._repo.delete_study_note(nid)
        self._current_note = None
        self.reload_notes()
        self.notes_changed.emit()

    def _wrap_selection(self, prefix: str, suffix: str) -> None:
        if not self._editor.isEnabled():
            return
        cursor = self._editor.textCursor()
        selected = cursor.selectedText()
        cursor.insertText(f"{prefix}{selected}{suffix}")
        self._editor.setFocus()

    def _toggle_preview(self, checked: bool) -> None:
        self._editor.setVisible(not checked)
        self._preview.setVisible(checked)
        if checked:
            self._preview.setMarkdown(self._editor.toPlainText())

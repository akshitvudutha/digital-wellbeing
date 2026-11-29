"""Mistake Notebook panel for capturing wrong attempts, corrections, explanations & exam revision."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyMistake
from database.repository import Repository
from ui.pages.study_workspace._style import MISTAKE_STATUS_META, clear_layout, make_status_pill


class _MistakeDialog(QDialog):
    def __init__(
        self,
        repo: Repository,
        subject_id: int,
        mistake: Optional[StudyMistake] = None,
        prefill_question_id: Optional[int] = None,
        prefill_question_text: str = "",
        prefill_topic_id: Optional[int] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._subject_id = subject_id
        self._mistake = mistake
        self._prefill_qid = mistake.question_id if mistake else prefill_question_id

        self.setWindowTitle("Edit Mistake Entry" if mistake else "Add Mistake Notebook Entry")
        self.setMinimumWidth(540)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._topic = QComboBox()
        self._topic.addItem("General (No Topic)", None)
        for t in repo.get_study_topics(subject_id):
            self._topic.addItem(t.name, t.id)
        target_tid = mistake.topic_id if mistake else prefill_topic_id
        if target_tid is not None:
            self._topic.setCurrentIndex(max(0, self._topic.findData(target_tid)))

        self._status = QComboBox()
        for key, (label, _var) in MISTAKE_STATUS_META.items():
            self._status.addItem(label, key)
        self._status.setCurrentIndex(
            max(0, self._status.findData(mistake.revision_status if mistake else "needs_revision"))
        )

        self._q_text = QTextEdit(mistake.question_text if mistake else prefill_question_text)
        self._q_text.setMaximumHeight(85)
        self._q_text.setPlaceholderText("Original problem statement or concept...")

        self._wrong = QTextEdit(mistake.wrong_attempt if mistake else "")
        self._wrong.setMaximumHeight(80)
        self._wrong.setPlaceholderText("What went wrong / bug / misconception...")

        self._correct = QTextEdit(mistake.correct_approach if mistake else "")
        self._correct.setMaximumHeight(80)
        self._correct.setPlaceholderText("Correct formula, fix, or solution approach...")

        self._expl = QTextEdit(mistake.student_explanation if mistake else "")
        self._expl.setMaximumHeight(75)
        self._expl.setPlaceholderText("Key takeaway in your own words to remember before exams...")

        form.addRow("Topic", self._topic)
        form.addRow("Revision Status", self._status)
        form.addRow("Original Question", self._q_text)
        form.addRow("Incorrect Attempt", self._wrong)
        form.addRow("Correct Approach / Answer", self._correct)
        form.addRow("Your Explanation", self._expl)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_accept(self) -> None:
        if not self._q_text.toPlainText().strip():
            QMessageBox.warning(self, "Missing Question", "Enter the original question statement.")
            return
        self.accept()

    def build_mistake(self) -> StudyMistake:
        return StudyMistake(
            id=self._mistake.id if self._mistake else None,
            subject_id=self._subject_id,
            topic_id=self._topic.currentData(),
            question_id=self._prefill_qid,
            question_text=self._q_text.toPlainText().strip(),
            wrong_attempt=self._wrong.toPlainText().strip(),
            correct_approach=self._correct.toPlainText().strip(),
            student_explanation=self._expl.toPlainText().strip(),
            revision_status=str(self._status.currentData() or "needs_revision"),
        )


class MistakeNotebookPanel(QWidget):
    """Subject-scoped or workspace-wide Mistake Notebook for fast pre-exam revision."""

    data_updated = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search mistakes, approaches, explanations...")
        self._search_edit.textChanged.connect(lambda _: self.reload_mistakes())
        bar.addWidget(self._search_edit, 2)

        self._status_filter = QComboBox()
        self._status_filter.addItem("All Entries", "all")
        self._status_filter.addItem("Needs Revision", "needs_revision")
        self._status_filter.addItem("Unreviewed", "unreviewed")
        self._status_filter.addItem("Mastered", "mastered")
        self._status_filter.currentIndexChanged.connect(lambda _: self.reload_mistakes())
        bar.addWidget(self._status_filter, 1)

        add_btn = QPushButton("+ Add Mistake Entry")
        add_btn.setObjectName("sw_primary_btn")
        add_btn.clicked.connect(self.add_new_mistake)
        bar.addWidget(add_btn)
        root.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        self._cards_layout = QVBoxLayout(container)
        self._cards_layout.setContentsMargins(0, 0, 0, 0)
        self._cards_layout.setSpacing(10)
        scroll.setWidget(container)
        root.addWidget(scroll, 1)

    def set_subject(self, subject_id: Optional[int]) -> None:
        self._subject_id = subject_id
        self.reload_mistakes()

    def reload_mistakes(self) -> None:
        clear_layout(self._cards_layout)
        status = str(self._status_filter.currentData() or "all")
        mistakes = self._repo.get_study_mistakes(
            subject_id=self._subject_id,
            revision_status=status,
            search=self._search_edit.text(),
        )
        subj_map = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}

        if not mistakes:
            empty = QLabel("No mistakes recorded under this filter yet.")
            empty.setObjectName("sw_hint")
            self._cards_layout.addWidget(empty)
            self._cards_layout.addStretch()
            return

        for m in mistakes:
            card = QFrame()
            card.setObjectName("sw_inner_card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(6)

            hdr = QHBoxLayout()
            label_text, variant = MISTAKE_STATUS_META.get(m.revision_status, (m.revision_status, "neutral"))
            hdr.addWidget(make_status_pill(label_text, variant))

            if self._subject_id is None:
                subj_lbl = QLabel(subj_map.get(m.subject_id, ""))
                subj_lbl.setObjectName("sw_code_badge")
                hdr.addWidget(subj_lbl)

            rec_txt = m.recorded_at.strftime("%d %b %Y") if m.recorded_at else ""
            meta = QLabel(f"Recorded {rec_txt} · Reviewed {m.review_count}×")
            meta.setObjectName("sw_hint")
            hdr.addWidget(meta)
            hdr.addStretch()

            rev_btn = QPushButton("Mark Mastered" if m.revision_status != "mastered" else "Flag Revision")
            rev_btn.setObjectName("sw_secondary_btn")
            next_st = "mastered" if m.revision_status != "mastered" else "needs_revision"
            rev_btn.clicked.connect(lambda _c=False, mid=m.id, st=next_st: self._mark_status(mid, st))
            hdr.addWidget(rev_btn)

            edit_btn = QPushButton("Edit")
            edit_btn.setObjectName("sw_secondary_btn")
            edit_btn.clicked.connect(lambda _c=False, entry=m: self._edit_mistake(entry))
            hdr.addWidget(edit_btn)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("sw_danger_btn")
            del_btn.clicked.connect(lambda _c=False, mid=m.id: self._delete_mistake(mid))
            hdr.addWidget(del_btn)
            cl.addLayout(hdr)

            q_lbl = QLabel(f"Question: {m.question_text}")
            q_lbl.setWordWrap(True)
            q_lbl.setObjectName("sw_section_title")
            cl.addWidget(q_lbl)

            if m.wrong_attempt:
                w_lbl = QLabel(f"✗ Incorrect Attempt: {m.wrong_attempt}")
                w_lbl.setWordWrap(True)
                w_lbl.setObjectName("sw_hint")
                cl.addWidget(w_lbl)
            if m.correct_approach:
                c_lbl = QLabel(f"✓ Correct Approach: {m.correct_approach}")
                c_lbl.setWordWrap(True)
                cl.addWidget(c_lbl)
            if m.student_explanation:
                e_lbl = QLabel(f"💡 Takeaway: {m.student_explanation}")
                e_lbl.setWordWrap(True)
                e_lbl.setObjectName("sw_hint")
                cl.addWidget(e_lbl)

            self._cards_layout.addWidget(card)
        self._cards_layout.addStretch()

    def add_new_mistake(
        self,
        prefill_question_id: Optional[int] = None,
        prefill_question_text: str = "",
        prefill_topic_id: Optional[int] = None,
    ) -> None:
        sid = self._subject_id
        if sid is None:
            subjects = self._repo.get_study_subjects(active_only=True)
            if not subjects:
                return
            sid = subjects[0].id
        dlg = _MistakeDialog(
            self._repo,
            sid,
            prefill_question_id=prefill_question_id,
            prefill_question_text=prefill_question_text,
            prefill_topic_id=prefill_topic_id,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._repo.save_study_mistake(dlg.build_mistake())
            self.reload_mistakes()
            self.data_updated.emit()

    def _edit_mistake(self, mistake: StudyMistake) -> None:
        dlg = _MistakeDialog(self._repo, mistake.subject_id, mistake=mistake, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._repo.save_study_mistake(dlg.build_mistake())
            self.reload_mistakes()
            self.data_updated.emit()

    def _mark_status(self, mistake_id: int, status: str) -> None:
        self._repo.mark_mistake_reviewed(mistake_id, status=status)
        self.reload_mistakes()
        self.data_updated.emit()

    def _delete_mistake(self, mistake_id: int) -> None:
        self._repo.delete_study_mistake(mistake_id)
        self.reload_mistakes()
        self.data_updated.emit()

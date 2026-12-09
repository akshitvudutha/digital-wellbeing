"""Revision primary section combining Revision Queue, Questions Needing Revision & Mistake Notebook."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from database.repository import Repository
from ui.pages.study_workspace._style import clear_layout, make_status_pill
from ui.pages.study_workspace.mistake_panel import MistakeNotebookPanel
from ui.widgets.flow_layout import FlowLayout


class RevisionSectionPanel(QWidget):
    """Revision section housing flagged questions, revision queue & subject Mistake Notebook."""

    SUB_QUEUE = 0
    SUB_MISTAKES = 1

    open_question_requested = Signal(int)
    data_updated = Signal()

    def __init__(
        self,
        repo: Repository,
        mistake_panel: MistakeNotebookPanel,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._mistake_panel = mistake_panel
        self._subject_id: Optional[int] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Wraps on narrow windows so the counts never force the page wider.
        bar = FlowLayout(hSpacing=6, vSpacing=6)
        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)

        self._queue_btn = QPushButton("Revision Queue (0)")
        self._queue_btn.setObjectName("sw_subnav_btn")
        self._queue_btn.setCheckable(True)
        self._queue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_group.addButton(self._queue_btn, self.SUB_QUEUE)
        bar.addWidget(self._queue_btn)

        self._mistakes_btn = QPushButton("Mistake Notebook (0)")
        self._mistakes_btn.setObjectName("sw_subnav_btn")
        self._mistakes_btn.setCheckable(True)
        self._mistakes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_group.addButton(self._mistakes_btn, self.SUB_MISTAKES)
        bar.addWidget(self._mistakes_btn)

        self._summary_lbl = QLabel("All caught up")
        self._summary_lbl.setObjectName("sw_code_badge")
        bar.addWidget(self._summary_lbl)
        root.addLayout(bar)

        self._btn_group.idClicked.connect(self.show_subview)

        self._stack = QStackedWidget()

        # 0: Questions Needing Revision + Pending Mistakes Queue
        queue_scroll = QScrollArea()
        queue_scroll.setWidgetResizable(True)
        queue_scroll.setFrameShape(QFrame.Shape.NoFrame)
        q_host = QWidget()
        self._q_host_layout = QVBoxLayout(q_host)
        self._q_host_layout.setContentsMargins(0, 0, 4, 16)
        self._q_host_layout.setSpacing(12)
        queue_scroll.setWidget(q_host)
        self._stack.addWidget(queue_scroll)

        # 1: Full Mistake Notebook
        self._stack.addWidget(self._mistake_panel)
        root.addWidget(self._stack, 1)

        self._mistake_panel.data_updated.connect(self._on_child_updated)
        self.show_subview(self.SUB_QUEUE)

    def _on_child_updated(self) -> None:
        self.refresh_queue()
        self.data_updated.emit()

    def set_subject(self, subject_id: Optional[int]) -> None:
        self._subject_id = subject_id
        self.refresh_queue()

    def show_subview(self, target: int | str) -> None:
        idx = self.SUB_MISTAKES if target in ("mistakes", self.SUB_MISTAKES) else self.SUB_QUEUE
        if idx == self.SUB_MISTAKES:
            self._mistakes_btn.setChecked(True)
        else:
            self._queue_btn.setChecked(True)
            self.refresh_queue()
        self._stack.setCurrentIndex(idx)

    def current_subview(self) -> int:
        return self._stack.currentIndex()

    def refresh_queue(self) -> None:
        clear_layout(self._q_host_layout)
        if self._subject_id is None:
            return

        queue = self._repo.get_revision_queue(self._subject_id)
        rev_questions = queue["questions"]
        rev_mistakes = queue["mistakes"]
        total_mistakes = len(self._repo.get_study_mistakes(self._subject_id))
        pending_total = len(rev_questions) + len(rev_mistakes)

        self._queue_btn.setText(f"Revision Queue ({pending_total})")
        self._mistakes_btn.setText(f"Mistake Notebook ({total_mistakes})")
        self._summary_lbl.setText(
            f"{len(rev_questions)} question{'s' if len(rev_questions) != 1 else ''} · "
            f"{len(rev_mistakes)} pending mistake{'s' if len(rev_mistakes) != 1 else ''}"
            if pending_total
            else "Revision queue clear"
        )

        # Questions Needing Revision Card
        q_card = QFrame()
        q_card.setObjectName("sw_card")
        qcl = QVBoxLayout(q_card)
        qcl.setContentsMargins(16, 14, 16, 14)
        qcl.setSpacing(8)
        q_hdr = QHBoxLayout()
        q_title = QLabel(f"Questions Needing Revision ({len(rev_questions)})")
        q_title.setObjectName("sw_section_title")
        q_hdr.addWidget(q_title)
        q_hdr.addStretch()
        qcl.addLayout(q_hdr)

        if not rev_questions:
            empty_q = QLabel(
                "No questions currently marked 'Needs Revision'. "
                "Flag challenging problems in Practice to build your pre-exam revision queue."
            )
            empty_q.setObjectName("sw_hint")
            empty_q.setWordWrap(True)
            qcl.addWidget(empty_q)
        else:
            for q in rev_questions:
                row = QFrame()
                row.setObjectName("sw_inner_card")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(12, 8, 12, 8)
                rl.setSpacing(8)
                rl.addWidget(make_status_pill("Needs Revision", "warning"))

                page_txt = f" [P.{q.page_number}]" if q.page_number else ""
                lbl = QLabel(f"{q.question_number + ' · ' if q.question_number else ''}{q.title or q.statement[:80]}{page_txt}")
                lbl.setWordWrap(True)
                rl.addWidget(lbl, 1)

                open_btn = QPushButton("Open in Practice")
                open_btn.setObjectName("sw_secondary_btn")
                open_btn.clicked.connect(lambda _c=False, qid=q.id: self.open_question_requested.emit(int(qid)))
                rl.addWidget(open_btn)

                done_btn = QPushButton("Mark Revised ✓")
                done_btn.setObjectName("sw_primary_btn")
                done_btn.clicked.connect(lambda _c=False, qid=q.id: self._mark_q_revised(int(qid)))
                rl.addWidget(done_btn)
                qcl.addWidget(row)
        self._q_host_layout.addWidget(q_card)

        # Mistakes Needing Revision Card
        m_card = QFrame()
        m_card.setObjectName("sw_card")
        mcl = QVBoxLayout(m_card)
        mcl.setContentsMargins(16, 14, 16, 14)
        mcl.setSpacing(8)
        m_hdr = QHBoxLayout()
        m_title = QLabel(f"Pending Mistake Entries ({len(rev_mistakes)})")
        m_title.setObjectName("sw_section_title")
        m_hdr.addWidget(m_title)
        m_hdr.addStretch()
        open_nb_btn = QPushButton("Open Full Mistake Notebook →")
        open_nb_btn.setObjectName("sw_secondary_btn")
        open_nb_btn.clicked.connect(lambda: self.show_subview(self.SUB_MISTAKES))
        m_hdr.addWidget(open_nb_btn)
        mcl.addLayout(m_hdr)

        if not rev_mistakes:
            empty_m = QLabel("All recorded mistakes are mastered, or none have been logged yet.")
            empty_m.setObjectName("sw_hint")
            empty_m.setWordWrap(True)
            mcl.addWidget(empty_m)
        else:
            for m in rev_mistakes:
                row = QFrame()
                row.setObjectName("sw_inner_card")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(12, 8, 12, 8)
                rl.setSpacing(8)
                rl.addWidget(make_status_pill("Review", "danger"))
                lbl = QLabel(m.question_text[:95])
                lbl.setWordWrap(True)
                rl.addWidget(lbl, 1)

                rev_btn = QPushButton("Mark Mastered ✓")
                rev_btn.setObjectName("sw_primary_btn")
                rev_btn.clicked.connect(lambda _c=False, mid=m.id: self._mark_mistake_mastered(int(mid)))
                rl.addWidget(rev_btn)
                mcl.addWidget(row)
        self._q_host_layout.addWidget(m_card)
        self._q_host_layout.addStretch()

    def _mark_q_revised(self, question_id: int) -> None:
        self._repo.mark_question_revised(question_id, completed=True)
        self.refresh_queue()
        self.data_updated.emit()

    def _mark_mistake_mastered(self, mistake_id: int) -> None:
        self._repo.mark_mistake_reviewed(mistake_id, status="mastered")
        self._mistake_panel.reload_mistakes()
        self.refresh_queue()
        self.data_updated.emit()

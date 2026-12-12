"""Practice primary section combining Unified Question Library, Code Practice & contextual Rough Notebook."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from database.repository import Repository
from ui.pages.study_workspace.coding_panel import CodingWorkspacePanel
from ui.pages.study_workspace.pdf_questions_panel import PdfQuestionsPanel
from ui.widgets.rough_notebook import RoughNotebookWidget


class PracticeSectionPanel(QWidget):
    """Practice section hosting Question Library, Coding Practice, and contextual Rough Notebook."""

    VIEW_QUESTIONS = 0
    VIEW_CODE = 1
    VIEW_ROUGH = 2

    def __init__(
        self,
        repo: Repository,
        pdf_panel: PdfQuestionsPanel,
        coding_panel: CodingWorkspacePanel,
        rough_panel: RoughNotebookWidget,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._pdf_panel = pdf_panel
        self._coding_panel = coding_panel
        self._rough_panel = rough_panel
        self._subject_id: Optional[int] = None
        self._last_primary_mode = self.VIEW_QUESTIONS
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(6)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        self._q_btn = QPushButton("Question Library (0)")
        self._q_btn.setObjectName("sw_subnav_btn")
        self._q_btn.setCheckable(True)
        self._q_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode_group.addButton(self._q_btn, self.VIEW_QUESTIONS)
        bar.addWidget(self._q_btn)

        self._code_btn = QPushButton("Solve")
        self._code_btn.setObjectName("sw_subnav_btn")
        self._code_btn.setCheckable(True)
        self._code_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode_group.addButton(self._code_btn, self.VIEW_CODE)
        bar.addWidget(self._code_btn)

        bar.addStretch()

        self._rough_toggle_btn = QPushButton("✏ Rough book")
        self._rough_toggle_btn.setObjectName("sw_subnav_btn")
        self._rough_toggle_btn.setCheckable(True)
        self._rough_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rough_toggle_btn.setToolTip("Open contextual Rough Notebook inside Practice without leaving your workflow")
        self._rough_toggle_btn.clicked.connect(self._on_rough_toggle_clicked)
        bar.addWidget(self._rough_toggle_btn)
        root.addLayout(bar)

        self._mode_group.idClicked.connect(self._on_primary_mode_clicked)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._pdf_panel.question_library_widget)  # 0: Questions
        self._stack.addWidget(self._coding_panel)                     # 1: Code Practice

        # 2: Contextual Rough Notebook Drawer View
        rough_wrap = QWidget()
        rwl = QVBoxLayout(rough_wrap)
        rwl.setContentsMargins(0, 0, 0, 0)
        rwl.setSpacing(8)

        rough_bar = QFrame()
        rough_bar.setObjectName("sw_inner_card")
        rbl = QHBoxLayout(rough_bar)
        rbl.setContentsMargins(12, 8, 12, 8)
        self._rough_ctx_lbl = QLabel("Rough Notebook · Contextual scratchpad (auto-saved)")
        self._rough_ctx_lbl.setObjectName("sw_hint")
        self._rough_ctx_lbl.setWordWrap(True)
        rbl.addWidget(self._rough_ctx_lbl, 1)
        close_rough_btn = QPushButton("← Back")
        close_rough_btn.setObjectName("sw_secondary_btn")
        close_rough_btn.clicked.connect(self.close_rough_notebook)
        rbl.addWidget(close_rough_btn)
        rwl.addWidget(rough_bar)
        rwl.addWidget(self._rough_panel, 1)
        self._stack.addWidget(rough_wrap)

        root.addWidget(self._stack, 1)

        self._pdf_panel.data_updated.connect(self.refresh_counts)
        self._coding_panel.data_updated.connect(self.refresh_counts)

        self.show_questions()

    def set_subject(self, subject_id: Optional[int], default_to_code: bool = False) -> None:
        self._subject_id = subject_id
        self.close_rough_notebook(save=False)
        self.refresh_counts()
        if default_to_code:
            self.show_code()
        else:
            self.show_questions()

    def refresh_counts(self) -> None:
        if self._subject_id is None:
            q_total = 0
        else:
            q_total = len(self._repo.get_study_questions(self._subject_id))
        self._q_btn.setText(f"Question Library ({q_total})")

    def current_view(self) -> int:
        return self._stack.currentIndex()

    def _on_primary_mode_clicked(self, idx: int) -> None:
        if self._stack.currentIndex() == self.VIEW_ROUGH:
            self._rough_panel.save_current_page()
            self._rough_toggle_btn.setChecked(False)
        if idx == self.VIEW_CODE:
            self.show_code()
        else:
            self.show_questions()

    def show_questions(self) -> None:
        if self._stack.currentIndex() == self.VIEW_ROUGH:
            self._rough_panel.save_current_page()
        self._last_primary_mode = self.VIEW_QUESTIONS
        self._q_btn.setChecked(True)
        self._rough_toggle_btn.setChecked(False)
        self._stack.setCurrentIndex(self.VIEW_QUESTIONS)

    def show_code(self) -> None:
        if self._stack.currentIndex() == self.VIEW_ROUGH:
            self._rough_panel.save_current_page()
        self._last_primary_mode = self.VIEW_CODE
        self._code_btn.setChecked(True)
        self._rough_toggle_btn.setChecked(False)
        self._stack.setCurrentIndex(self.VIEW_CODE)

    def _active_context_question_id(self) -> Optional[int]:
        if self._last_primary_mode == self.VIEW_CODE and self._coding_panel._current_question:
            return self._coding_panel._current_question.id
        if self._pdf_panel._current_question:
            return self._pdf_panel._current_question.id
        return None

    def _on_rough_toggle_clicked(self, checked: bool) -> None:
        if checked:
            self.open_rough_notebook(self._active_context_question_id())
        else:
            self.close_rough_notebook()

    def open_rough_notebook(self, question_id: Optional[int] = None) -> None:
        if self._pdf_panel._dirty:
            self._pdf_panel.save_current_question()
        qid = question_id if question_id is not None else self._active_context_question_id()
        if self._subject_id is not None:
            self._rough_panel.set_subject(self._subject_id, question_id=qid)
        if qid:
            q = self._repo.get_study_question(qid)
            qname = f" — {q.question_number or q.title}" if q else ""
            stmt = (q.statement or "").replace("\n", " ") if q else ""
            if len(stmt) > 220:
                stmt = stmt[:217] + "…"
            self._rough_ctx_lbl.setText(f"<b>Rough book{qname}</b> · saved automatically<br>{stmt}")
        else:
            self._rough_ctx_lbl.setText("<b>Rough book</b> · saved automatically")
        self._rough_toggle_btn.setChecked(True)
        self._stack.setCurrentIndex(self.VIEW_ROUGH)

    def close_rough_notebook(self, save: bool = True) -> None:
        if save and self._stack.currentIndex() == self.VIEW_ROUGH:
            self._rough_panel.save_current_page()
        self._rough_toggle_btn.setChecked(False)
        if self._last_primary_mode == self.VIEW_CODE:
            self._code_btn.setChecked(True)
            self._stack.setCurrentIndex(self.VIEW_CODE)
        else:
            self._q_btn.setChecked(True)
            self._stack.setCurrentIndex(self.VIEW_QUESTIONS)

    def open_question(self, question_id: int, prefer_code: bool = False) -> None:
        if prefer_code:
            self.show_code()
            self._coding_panel.open_question(question_id)
        else:
            self.show_questions()
            self._pdf_panel.open_question(question_id)

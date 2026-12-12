"""Single-subject unified workspace view organized into Overview, Materials, Practice & Revision."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from database.models import StudySubject
from database.repository import Repository
from ui.pages.study_workspace._style import make_status_pill
from ui.pages.study_workspace.coding_panel import CodingWorkspacePanel
from ui.pages.study_workspace.formula_panel import FormulaLibraryPanel
from ui.pages.study_workspace.materials_panel import MaterialsSectionPanel
from ui.pages.study_workspace.mistake_panel import MistakeNotebookPanel
from ui.pages.study_workspace.notes_panel import SubjectNotesPanel
from ui.pages.study_workspace.pdf_questions_panel import PdfQuestionsPanel
from ui.pages.study_workspace.practice_panel import PracticeSectionPanel
from ui.pages.study_workspace.progress_panel import SubjectProgressPanel
from ui.pages.study_workspace.revision_panel import RevisionSectionPanel
from ui.widgets.rough_notebook import RoughNotebookWidget
from ui.widgets.segmented_control import SegmentedControl
from ui.widgets.study_music_bar import StudyMusicBar


class _RepoSettings:
    """Minimal get/set settings adapter over the workspace's repository."""

    def __init__(self, repo: Repository) -> None:
        self._repo = repo

    def get(self, key: str, default: str = "") -> str:
        return self._repo.get_setting(key) or default

    def set(self, key: str, value: str) -> None:
        self._repo.set_setting(key, value)


class SubjectWorkspaceView(QWidget):
    """Unified four-section subject workspace: Overview, Materials, Practice & Revision."""

    back_requested = Signal()
    calculator_toggle_requested = Signal()
    start_focus_requested = Signal(int)  # subject_id
    restore_requested = Signal(int)      # subject_id
    subject_data_changed = Signal()

    # Primary 4-section architecture
    SECTION_OVERVIEW = 0
    SECTION_MATERIALS = 1
    SECTION_PRACTICE = 2
    SECTION_REVISION = 3

    # Fine-grained targets preserved for deep-links and existing caller compatibility
    TAB_OVERVIEW = SECTION_OVERVIEW
    TAB_NOTES = 101
    TAB_PDF_QUESTIONS = 102
    TAB_CODE = 103
    TAB_ROUGH = 104
    TAB_FORMULAS = 105
    TAB_MISTAKES = 106

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject: Optional[StudySubject] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        # Subject Breadcrumb & Section Navigation Header
        hdr = QFrame()
        hdr.setObjectName("sw_inner_card")
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        back_btn = QPushButton("← All Subjects")
        back_btn.setObjectName("sw_secondary_btn")
        back_btn.clicked.connect(self._on_back)
        top_row.addWidget(back_btn)

        self._code_badge = QLabel("SUBJ")
        self._code_badge.setObjectName("sw_code_badge")
        top_row.addWidget(self._code_badge)

        self._title_lbl = QLabel("Subject Workspace")
        self._title_lbl.setObjectName("sw_title")
        self._title_lbl.setMinimumWidth(140)
        self._title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top_row.addWidget(self._title_lbl, 1)

        self._desc_lbl = QLabel("")
        self._desc_lbl.setObjectName("sw_hint")
        self._desc_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top_row.addWidget(self._desc_lbl, 1)

        self._archived_badge = make_status_pill("Archived", "warning")
        self._archived_badge.setVisible(False)
        top_row.addWidget(self._archived_badge)

        self._restore_btn = QPushButton("Restore Subject")
        self._restore_btn.setObjectName("sw_primary_btn")
        self._restore_btn.setVisible(False)
        self._restore_btn.clicked.connect(
            lambda: self.restore_requested.emit(int(self._subject.id)) if self._subject and self._subject.id else None
        )
        top_row.addWidget(self._restore_btn)

        self._music_bar = StudyMusicBar(settings=_RepoSettings(self._repo))
        top_row.addWidget(self._music_bar)

        self._focus_btn = QPushButton("▶ Start Focus")
        self._focus_btn.setObjectName("sw_secondary_btn")
        self._focus_btn.clicked.connect(self._on_start_focus_clicked)
        top_row.addWidget(self._focus_btn)

        calc_btn = QPushButton("🧮 Calculator")
        calc_btn.setObjectName("sw_primary_btn")
        calc_btn.clicked.connect(self.calculator_toggle_requested.emit)
        top_row.addWidget(calc_btn)
        hl.addLayout(top_row)

        segments = [
            ("Overview", self.SECTION_OVERVIEW),
            ("Materials", self.SECTION_MATERIALS),
            ("Practice", self.SECTION_PRACTICE),
            ("Revision", self.SECTION_REVISION),
        ]
        self._tabs = SegmentedControl(segments, default_index=self.SECTION_OVERVIEW)
        self._tabs.index_changed.connect(self._on_tab_changed)
        hl.addWidget(self._tabs)
        root.addWidget(hdr)

        # Reusable domain panels (parented cleanly for lifecycle & state sync)
        self._progress_panel = SubjectProgressPanel(repo=self._repo)
        self._notes_panel = SubjectNotesPanel(repo=self._repo)
        self._pdf_panel = PdfQuestionsPanel(repo=self._repo, parent=self)
        self._coding_panel = CodingWorkspacePanel(repo=self._repo)
        self._rough_panel = RoughNotebookWidget(repo=self._repo)
        self._formula_panel = FormulaLibraryPanel(repo=self._repo)
        self._mistake_panel = MistakeNotebookPanel(repo=self._repo)

        # Compose 4 structured section views reusing all existing panel widgets
        self._materials_panel = MaterialsSectionPanel(
            self._repo,
            self._pdf_panel,
            self._notes_panel,
            self._formula_panel,
        )
        self._practice_panel = PracticeSectionPanel(
            self._repo,
            self._pdf_panel,
            self._coding_panel,
            self._rough_panel,
        )
        self._revision_panel = RevisionSectionPanel(
            self._repo,
            self._mistake_panel,
        )

        # Wire cross-section academic workflows cleanly
        self._progress_panel.open_section_requested.connect(self.switch_tab)
        self._progress_panel.open_question_requested.connect(self._open_question_from_progress)
        self._progress_panel.open_note_requested.connect(self._open_note_from_overview)
        self._progress_panel.open_document_requested.connect(self._open_pdf_from_code)
        self._progress_panel.open_mistakes_requested.connect(lambda: self.switch_tab(self.TAB_MISTAKES))
        self._progress_panel.topics_changed.connect(self._sync_after_topic_or_data_change)

        self._materials_panel.open_practice_question_requested.connect(self._open_question_from_pdf_banner)
        self._materials_panel.data_updated.connect(self._sync_after_data_update)

        self._pdf_panel.open_in_code_requested.connect(self._open_question_in_code)
        self._pdf_panel.open_in_rough_requested.connect(self._open_question_in_rough)
        self._pdf_panel.send_to_mistake_requested.connect(self._send_question_to_mistake)
        self._pdf_panel.open_pdf_requested.connect(self._open_pdf_from_code)
        self._pdf_panel.data_updated.connect(self._sync_after_data_update)

        self._coding_panel.open_pdf_requested.connect(self._open_pdf_from_code)
        self._coding_panel.open_rough_requested.connect(self._open_question_in_rough)
        self._coding_panel.data_updated.connect(self._sync_after_data_update)
        self._notes_panel.notes_changed.connect(self._sync_after_data_update)
        self._formula_panel.data_updated.connect(self._sync_after_data_update)
        self._rough_panel.data_updated.connect(self._sync_after_data_update)
        self._mistake_panel.data_updated.connect(self._sync_after_data_update)

        self._revision_panel.open_question_requested.connect(self._open_question_from_progress)
        self._revision_panel.data_updated.connect(self._sync_after_data_update)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._progress_panel)    # 0: Overview
        self._stack.addWidget(self._materials_panel)   # 1: Materials
        self._stack.addWidget(self._practice_panel)    # 2: Practice
        self._stack.addWidget(self._revision_panel)    # 3: Revision
        root.addWidget(self._stack, 1)

    def sync_subject_header(self, subject: StudySubject) -> None:
        self._subject = subject
        self._title_lbl.setText(subject.name)
        self._code_badge.setText(subject.subject_code or subject.name[:4].upper())
        self._desc_lbl.setText(subject.description)
        is_archived = not subject.is_active
        self._archived_badge.setVisible(is_archived)
        self._restore_btn.setVisible(is_archived)

    def _on_start_focus_clicked(self) -> None:
        if not self._subject or not self._subject.id:
            return
        if not self._subject.is_active:
            ans = QMessageBox.question(
                self,
                "Subject Is Archived",
                f"'{self._subject.name}' is currently archived.\n\n"
                "Restore it to active subjects before starting a focus session?",
                QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
                QMessageBox.StandardButton.Cancel,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self.restore_requested.emit(int(self._subject.id))
                refreshed = self._repo.get_study_subject(int(self._subject.id))
                if refreshed and refreshed.is_active:
                    self.start_focus_requested.emit(int(self._subject.id))
            return
        self.start_focus_requested.emit(int(self._subject.id))

    def load_subject(self, subject: StudySubject, preferred_tab: Optional[int] = None) -> None:
        self.flush_pending_saves()
        self.sync_subject_header(subject)

        sid = subject.id
        is_programming = subject.workspace_kind == "programming"
        self._progress_panel.set_subject(sid)
        self._notes_panel.set_subject(sid)
        self._pdf_panel.set_subject(sid)
        self._coding_panel.set_subject(sid)
        self._rough_panel.set_subject(sid)
        self._formula_panel.set_subject(sid)
        self._mistake_panel.set_subject(sid)

        self._materials_panel.set_subject(sid)
        self._practice_panel.set_subject(sid, default_to_code=is_programming)
        self._revision_panel.set_subject(sid)

        if preferred_tab is not None:
            self.switch_tab(preferred_tab)
        else:
            self.switch_tab(self.SECTION_OVERVIEW)

    def switch_tab(self, target: int) -> None:
        self.flush_pending_saves()
        if target in (
            self.SECTION_OVERVIEW,
            self.SECTION_MATERIALS,
            self.SECTION_PRACTICE,
            self.SECTION_REVISION,
        ):
            section_idx = target
        elif target == self.TAB_NOTES:
            section_idx = self.SECTION_MATERIALS
            self._materials_panel.show_subview(MaterialsSectionPanel.SUB_NOTES)
        elif target == self.TAB_PDF_QUESTIONS:
            section_idx = self.SECTION_MATERIALS
            self._materials_panel.show_subview(MaterialsSectionPanel.SUB_PDF)
        elif target == self.TAB_FORMULAS:
            section_idx = self.SECTION_MATERIALS
            self._materials_panel.show_subview(MaterialsSectionPanel.SUB_FORMULAS)
        elif target == self.TAB_CODE:
            section_idx = self.SECTION_PRACTICE
            self._practice_panel.show_code()
        elif target == self.TAB_ROUGH:
            section_idx = self.SECTION_PRACTICE
            self._practice_panel.open_rough_notebook()
        elif target == self.TAB_MISTAKES:
            section_idx = self.SECTION_REVISION
            self._revision_panel.show_subview(RevisionSectionPanel.SUB_MISTAKES)
        else:
            section_idx = self.SECTION_OVERVIEW

        self._tabs.set_current_index(section_idx)
        self._stack.setCurrentIndex(section_idx)
        self._refresh_visible_section(section_idx)

    def _on_tab_changed(self, index: int) -> None:
        self.flush_pending_saves()
        self._stack.setCurrentIndex(index)
        self._refresh_visible_section(index)

    def _refresh_visible_section(self, section_idx: int) -> None:
        if section_idx == self.SECTION_OVERVIEW:
            self._progress_panel.refresh()
        elif section_idx == self.SECTION_MATERIALS:
            self._materials_panel.refresh_counts()
        elif section_idx == self.SECTION_PRACTICE:
            self._practice_panel.refresh_counts()
        elif section_idx == self.SECTION_REVISION:
            self._revision_panel.refresh_queue()

    def _sync_after_topic_or_data_change(self) -> None:
        self._notes_panel._reload_topic_combos()
        self._pdf_panel.refresh_metadata()
        self._coding_panel.reload_topics()
        self._rough_panel._refresh_meta_combos()
        self._formula_panel.refresh_topics()
        self._materials_panel.refresh_counts()
        self._practice_panel.refresh_counts()
        self._revision_panel.refresh_queue()
        self.subject_data_changed.emit()

    def _sync_after_data_update(self) -> None:
        self._materials_panel.refresh_counts()
        self._practice_panel.refresh_counts()
        self._revision_panel.refresh_queue()
        if self._stack.currentIndex() == self.SECTION_OVERVIEW:
            self._progress_panel.refresh()
        self.subject_data_changed.emit()

    def _open_question_from_progress(self, question_id: int) -> None:
        prefer_code = bool(self._subject and self._subject.workspace_kind == "programming")
        self.switch_tab(self.SECTION_PRACTICE)
        self._practice_panel.open_question(question_id, prefer_code=prefer_code)

    def _open_question_from_pdf_banner(self, question_id: int) -> None:
        prefer_code = bool(self._subject and self._subject.workspace_kind == "programming")
        self.switch_tab(self.SECTION_PRACTICE)
        self._practice_panel.open_question(question_id, prefer_code=prefer_code)

    def _open_note_from_overview(self, note_id: int) -> None:
        self.switch_tab(self.TAB_NOTES)
        self._notes_panel.reload_notes(select_note_id=note_id)

    def _open_question_in_code(self, question_id: int) -> None:
        self.switch_tab(self.SECTION_PRACTICE)
        self._practice_panel.open_question(question_id, prefer_code=True)

    def _open_question_in_rough(self, question_id: int) -> None:
        self.switch_tab(self.SECTION_PRACTICE)
        self._practice_panel.open_rough_notebook(question_id=question_id)

    def _open_pdf_from_code(self, document_id: int, page_number: int = 1) -> None:
        self.switch_tab(self.SECTION_MATERIALS)
        self._materials_panel.open_document(document_id, max(1, page_number))

    def _send_question_to_mistake(self, question_id: int) -> None:
        q = self._repo.get_study_question(question_id)
        if q is None:
            return
        self.switch_tab(self.TAB_MISTAKES)
        self._mistake_panel.add_new_mistake(
            prefill_question_id=q.id,
            prefill_question_text=f"{q.question_number + ': ' if q.question_number else ''}{q.statement}",
            prefill_topic_id=q.topic_id,
        )

    def flush_pending_saves(self) -> None:
        if hasattr(self, "_notes_panel"):
            self._notes_panel.save_current_note()
        if hasattr(self, "_rough_panel"):
            self._rough_panel.save_current_page()
        if hasattr(self, "_pdf_panel") and self._pdf_panel._dirty:
            self._pdf_panel.save_current_question()
        if hasattr(self, "_coding_panel"):
            self._coding_panel.flush_pending_save()

    def _on_back(self) -> None:
        self.flush_pending_saves()
        self.back_requested.emit()

    def cleanup_handles(self) -> None:
        self.flush_pending_saves()
        self._music_bar.shutdown()
        self._pdf_panel.cleanup_handles()

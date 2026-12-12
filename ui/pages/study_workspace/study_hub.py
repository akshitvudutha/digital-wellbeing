"""Top-level Subject Dashboard & Study Workspace hub with globally accessible Scientific Calculator."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from database.models import DuplicateArchivedSubjectError, StudySubject
from database.repository import Repository
from ui.icons import get_icon
from ui.pages.study_workspace._style import apply_study_workspace_theme, clear_layout, make_status_pill
from ui.pages.study_workspace.mistake_panel import MistakeNotebookPanel
from ui.pages.study_workspace.subject_view import SubjectWorkspaceView
from ui.theme import ThemeManager
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.scientific_calculator import ScientificCalculatorWidget


_SUBJECT_COLORS = [
    ("Blue", "#3B82F6"),
    ("Violet", "#8B5CF6"),
    ("Amber", "#F59E0B"),
    ("Emerald", "#10B981"),
    ("Pink", "#EC4899"),
    ("Cyan", "#06B6D4"),
]

_WORKSPACE_KINDS = [
    ("General Academic", "general", "book"),
    ("Programming (C / Code Practice)", "programming", "code"),
    ("Mathematics", "math", "formula"),
    ("Engineering / Circuits", "engineering", "system"),
    ("Science / Chemistry", "science", "leaf"),
    ("Language / Literature", "language", "book"),
]


class _SubjectDialog(QDialog):
    def __init__(self, subject: Optional[StudySubject] = None, parent=None) -> None:
        super().__init__(parent)
        self._subject = subject
        self.requested_action: Optional[str] = None
        self.setWindowTitle("Edit Subject" if subject else "Add Custom Subject")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._name = QLineEdit(subject.name if subject else "")
        self._name.setPlaceholderText("e.g. Data Structures, Physics, Applied Mechanics")

        self._code = QLineEdit(subject.subject_code if subject else "")
        self._code.setPlaceholderText("Short badge code e.g. DSA, PHY")

        self._kind = QComboBox()
        for label, kind, icon in _WORKSPACE_KINDS:
            self._kind.addItem(label, (kind, icon))
        if subject:
            for i in range(self._kind.count()):
                if self._kind.itemData(i)[0] == subject.workspace_kind:
                    self._kind.setCurrentIndex(i)
                    break

        self._color = QComboBox()
        for cname, cval in _SUBJECT_COLORS:
            self._color.addItem(cname, cval)
        if subject:
            idx = self._color.findData(subject.color)
            if idx >= 0:
                self._color.setCurrentIndex(idx)

        self._desc = QLineEdit(subject.description if subject else "")
        self._desc.setPlaceholderText("Optional course description or syllabus focus...")

        self._daily_min = QSpinBox()
        self._daily_min.setRange(0, 600)
        self._daily_min.setValue(subject.daily_target_minutes if subject else 60)
        self._daily_min.setSuffix(" min/day")

        form.addRow("Subject Name", self._name)
        form.addRow("Code", self._code)
        form.addRow("Workspace Type", self._kind)
        form.addRow("Accent Color", self._color)
        form.addRow("Description", self._desc)
        form.addRow("Daily Target", self._daily_min)
        layout.addLayout(form)

        if subject is not None:
            sec_row = QHBoxLayout()
            toggle_lbl = "Archive Subject" if subject.is_active else "Restore Subject"
            toggle_btn = QPushButton(toggle_lbl)
            toggle_btn.setObjectName("sw_secondary_btn")
            toggle_btn.clicked.connect(
                lambda: self._request_action("archive" if subject.is_active else "restore")
            )
            sec_row.addWidget(toggle_btn)

            del_perm_btn = QPushButton("Delete Permanently...")
            del_perm_btn.setObjectName("sw_danger_btn")
            del_perm_btn.clicked.connect(lambda: self._request_action("delete"))
            sec_row.addWidget(del_perm_btn)
            sec_row.addStretch()
            layout.addLayout(sec_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _request_action(self, action: str) -> None:
        self.requested_action = action
        self.reject()

    def _on_accept(self) -> None:
        if not self._name.text().strip():
            QMessageBox.warning(self, "Missing Name", "Enter a subject name.")
            return
        self.accept()

    def build_subject(self) -> StudySubject:
        kind, icon = self._kind.currentData()
        name = self._name.text().strip()
        code = self._code.text().strip() or name[:4].upper()
        return StudySubject(
            id=self._subject.id if self._subject else None,
            name=name,
            subject_code=code,
            color=str(self._color.currentData() or "#10B981"),
            icon_name=icon,
            description=self._desc.text().strip(),
            workspace_kind=kind,
            daily_target_minutes=self._daily_min.value(),
            weekly_target_minutes=self._subject.weekly_target_minutes if self._subject else self._daily_min.value() * 5,
            is_active=self._subject.is_active if self._subject else True,
        )


class StudyWorkspacePage(QWidget):
    """Subjects page: per-subject PDFs, notes, coding practice, formulas, mistakes and revision."""

    start_focus_requested = Signal(int)

    VIEW_DASHBOARD = 0
    VIEW_SUBJECT = 1
    VIEW_GLOBAL_MISTAKES = 2

    def __init__(self, repo: Optional[Repository] = None, parent=None, seed_defaults: bool = True) -> None:
        """
        seed_defaults: seed the canonical first-year B.Tech subjects right away.
        The main window passes False and lets the page seed lazily on first show,
        after the student setup wizard has recorded the student's level, so that
        school students are not given engineering subjects (EDC, PPS, ...).
        """
        super().__init__(parent)
        self.setObjectName("study_workspace_root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._repo = repo or Repository()
        self._defaults_checked = False
        if seed_defaults:
            self._repo.ensure_default_workspace_subjects()
            self._defaults_checked = True
        self._active_subject_id: Optional[int] = None

        self._build_ui()
        self._build_floating_calculator()
        # Inside a subject the header has its own Calculator button; the floating
        # pill would sit on top of the editor, so only show it on other views.
        self._stack.currentChanged.connect(self._sync_floating_calc_visibility)
        self._sync_floating_calc_visibility(self._stack.currentIndex())

        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._apply_theme()
        self.refresh_dashboard()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._defaults_checked:
            self._defaults_checked = True
            # The default subject set is the B.Tech first-year syllabus; only
            # seed it for students who chose B.Tech in the setup wizard.
            if (self._repo.get_setting("academic_level") or "") == "btech":
                self._repo.ensure_default_workspace_subjects()
                self.refresh_dashboard()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        # View 0: Subject Dashboard
        self._dashboard_view = QWidget()
        dl = QVBoxLayout(self._dashboard_view)
        dl.setContentsMargins(24, 18, 24, 18)
        dl.setSpacing(14)

        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title = QLabel("Subjects")
        title.setObjectName("sw_title")
        subtitle = QLabel(
            "Everything for each subject in one place: PDFs, notes, formulas, practice questions and revision."
        )
        subtitle.setObjectName("sw_subtitle")
        subtitle.setWordWrap(True)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        hdr.addLayout(title_box, 1)

        # Header actions wrap under each other on narrow windows instead of
        # forcing the whole workspace wider than a small laptop screen.
        actions = QWidget()
        actions_layout = FlowLayout(actions, margin=0, hSpacing=8, vSpacing=8)

        mistake_hub_btn = QPushButton("Mistake Notebook")
        mistake_hub_btn.setObjectName("sw_secondary_btn")
        mistake_hub_btn.clicked.connect(self.open_global_mistakes)
        actions_layout.addWidget(mistake_hub_btn)

        calc_top_btn = QPushButton("🧮 Calculator")
        calc_top_btn.setObjectName("sw_secondary_btn")
        calc_top_btn.clicked.connect(self.toggle_calculator)
        actions_layout.addWidget(calc_top_btn)

        add_subj_btn = QPushButton("+ Add Subject")
        add_subj_btn.setObjectName("sw_primary_btn")
        add_subj_btn.clicked.connect(self._add_subject)
        actions_layout.addWidget(add_subj_btn)
        hdr.addWidget(actions, 0, Qt.AlignmentFlag.AlignTop)
        dl.addLayout(hdr)

        # Global Search + Active/Archived Filter + Summary Strip
        bar = QHBoxLayout()
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Filter subjects...")
        self._search_edit.textChanged.connect(lambda _: self.refresh_dashboard())
        bar.addWidget(self._search_edit, 1)

        self._status_filter = QComboBox()
        self._status_filter.addItem("Active (0)", "active")
        self._status_filter.addItem("Archived (0)", "archived")
        self._status_filter.addItem("All (0)", "all")
        self._status_filter.currentIndexChanged.connect(lambda _: self.refresh_dashboard())
        bar.addWidget(self._status_filter)

        self._archived_shortcut_btn = QPushButton("")
        self._archived_shortcut_btn.setObjectName("sw_secondary_btn")
        self._archived_shortcut_btn.clicked.connect(self._toggle_archived_filter)
        self._archived_shortcut_btn.setVisible(False)
        bar.addWidget(self._archived_shortcut_btn)

        self._global_rev_lbl = QLabel("")
        self._global_rev_lbl.setObjectName("sw_code_badge")
        bar.addWidget(self._global_rev_lbl)
        dl.addLayout(bar)

        scroll = QScrollArea()
        scroll.setObjectName("sw_scroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        cards_host = QWidget()
        cards_host.setObjectName("sw_scroll_content")
        self._grid = QGridLayout(cards_host)
        self._grid.setContentsMargins(0, 4, 4, 24)
        self._grid.setSpacing(14)
        scroll.setWidget(cards_host)
        dl.addWidget(scroll, 1)

        self._stack.addWidget(self._dashboard_view)

        # View 1: Single Subject Workspace
        self._subject_view = SubjectWorkspaceView(repo=self._repo)
        self._subject_view.back_requested.connect(self.show_dashboard)
        self._subject_view.calculator_toggle_requested.connect(self.toggle_calculator)
        self._subject_view.start_focus_requested.connect(self.start_focus_requested.emit)
        self._subject_view.restore_requested.connect(self._restore_subject_by_id)
        self._subject_view.subject_data_changed.connect(self.refresh_dashboard)
        self._stack.addWidget(self._subject_view)

        # View 2: All-Subjects Mistake Notebook
        self._global_mistakes_view = QWidget()
        gml = QVBoxLayout(self._global_mistakes_view)
        gml.setContentsMargins(32, 24, 32, 24)
        gml.setSpacing(12)
        gm_hdr = QHBoxLayout()
        back_gm = QPushButton("← All Subjects")
        back_gm.setObjectName("sw_secondary_btn")
        back_gm.clicked.connect(self.show_dashboard)
        gm_hdr.addWidget(back_gm)
        gm_title = QLabel("All-Subjects Mistake Notebook")
        gm_title.setObjectName("sw_title")
        gm_hdr.addWidget(gm_title)
        gm_hdr.addStretch()
        gml.addLayout(gm_hdr)

        self._global_mistakes_panel = MistakeNotebookPanel(repo=self._repo)
        self._global_mistakes_panel.data_updated.connect(self.refresh_dashboard)
        gml.addWidget(self._global_mistakes_panel, 1)
        self._stack.addWidget(self._global_mistakes_view)

    def _build_floating_calculator(self) -> None:
        """Create non-obtrusive floating calculator pill and drawer accessible anywhere in Study Workspace."""
        self._floating_calc_btn = QPushButton("🧮 Calc", self)
        self._floating_calc_btn.setObjectName("sw_floating_calc_btn")
        self._floating_calc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._floating_calc_btn.setToolTip("Open Scientific Calculator without leaving your study screen")
        self._floating_calc_btn.clicked.connect(self.toggle_calculator)
        self._floating_calc_btn.raise_()

        self._calc_drawer = ScientificCalculatorWidget(
            repo=self._repo, show_close_button=True, parent=self
        )
        self._calc_drawer.setFixedSize(365, 510)
        self._calc_drawer.setVisible(False)
        self._calc_drawer.close_requested.connect(lambda: self.set_calculator_visible(False))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition_calculator_overlays()

    def _reposition_calculator_overlays(self) -> None:
        margin = 18
        bw, bh = 104, 42
        self._floating_calc_btn.setGeometry(
            max(margin, self.width() - bw - margin),
            max(margin, self.height() - bh - margin),
            bw,
            bh,
        )
        avail_w = max(280, self.width() - margin * 2)
        avail_h = max(320, self.height() - bh - margin * 2 - 8)
        dw = min(365, avail_w)
        dh = min(510, avail_h)
        self._calc_drawer.setFixedSize(dw, dh)
        self._calc_drawer.move(
            max(margin, self.width() - dw - margin),
            max(margin, self.height() - dh - bh - margin - 8),
        )

    def _sync_floating_calc_visibility(self, index: int) -> None:
        self._floating_calc_btn.setVisible(index != self.VIEW_SUBJECT)

    def toggle_calculator(self) -> None:
        self.set_calculator_visible(self._calc_drawer.isHidden())

    def set_calculator_visible(self, visible: bool) -> None:
        self._reposition_calculator_overlays()
        self._calc_drawer.set_subject_id(self._active_subject_id)
        self._calc_drawer.setVisible(visible)
        if visible:
            self._calc_drawer.raise_()
            self._floating_calc_btn.raise_()
            self._calc_drawer._input.setFocus()

    # ─── Navigation & Dashboard ──────────────────────────────────────────────

    def show_dashboard(self) -> None:
        self._active_subject_id = None
        self._calc_drawer.set_subject_id(None)
        self._stack.setCurrentIndex(self.VIEW_DASHBOARD)
        self.refresh_dashboard()

    def open_global_mistakes(self) -> None:
        self._global_mistakes_panel.set_subject(None)
        self._stack.setCurrentIndex(self.VIEW_GLOBAL_MISTAKES)

    def open_subject(self, subject_id: int, preferred_tab: Optional[int] = None) -> None:
        subj = self._repo.get_study_subject(subject_id)
        if subj is None:
            return
        self._active_subject_id = subj.id
        self._calc_drawer.set_subject_id(subj.id)
        self._subject_view.load_subject(subj, preferred_tab=preferred_tab)
        self._stack.setCurrentIndex(self.VIEW_SUBJECT)

    def on_data_changed(self) -> None:
        """Called by MainWindow when switching pages or refreshing data."""
        if self._stack.currentIndex() == self.VIEW_DASHBOARD:
            self.refresh_dashboard()
        elif self._stack.currentIndex() == self.VIEW_SUBJECT and self._active_subject_id:
            subj = self._repo.get_study_subject(self._active_subject_id)
            if subj is not None:
                self._subject_view.sync_subject_header(subj)
            self._subject_view._sync_after_data_update()
        elif self._stack.currentIndex() == self.VIEW_GLOBAL_MISTAKES:
            self._global_mistakes_panel.reload_mistakes()

    def set_subject_filter(self, mode: str) -> None:
        idx = self._status_filter.findData(mode)
        if idx >= 0:
            self._status_filter.setCurrentIndex(idx)

    def _toggle_archived_filter(self) -> None:
        curr = str(self._status_filter.currentData() or "active")
        self.set_subject_filter("active" if curr == "archived" else "archived")

    def refresh_dashboard(self) -> None:
        clear_layout(self._grid)
        all_summaries = self._repo.get_all_subjects_workspace_summary(active_only=False)
        active_count = sum(1 for row in all_summaries if row["subject"].is_active)
        archived_count = len(all_summaries) - active_count

        self._status_filter.blockSignals(True)
        self._status_filter.setItemText(0, f"Active ({active_count})")
        self._status_filter.setItemText(1, f"Archived ({archived_count})")
        self._status_filter.setItemText(2, f"All ({len(all_summaries)})")
        self._status_filter.blockSignals(False)

        mode = str(self._status_filter.currentData() or "active")
        if mode == "archived":
            self._archived_shortcut_btn.setText("← Active Subjects")
            self._archived_shortcut_btn.setVisible(True)
        elif archived_count > 0:
            self._archived_shortcut_btn.setText(f"Archived ({archived_count})")
            self._archived_shortcut_btn.setVisible(True)
        else:
            self._archived_shortcut_btn.setVisible(False)

        if mode == "active":
            summaries = [row for row in all_summaries if row["subject"].is_active]
        elif mode == "archived":
            summaries = [row for row in all_summaries if not row["subject"].is_active]
        else:
            summaries = list(all_summaries)

        q_filter = self._search_edit.text().strip().lower()
        if q_filter:
            summaries = [
                row for row in summaries
                if q_filter in row["subject"].name.lower()
                or q_filter in row["subject"].subject_code.lower()
                or q_filter in row["subject"].description.lower()
            ]

        queue = self._repo.get_revision_queue(subject_id=None)
        rev_count = len(queue["questions"]) + len(queue["mistakes"])
        self._global_rev_lbl.setText(
            f"{rev_count} items in revision queue" if rev_count else "Revision queue clear"
        )

        if not summaries:
            if q_filter:
                msg = "No matching subjects found under this filter."
            elif mode == "archived":
                msg = "No archived subjects. Archiving an active subject keeps its workspace & records safe here."
            else:
                msg = (
                    "No active subjects. Click 'Archived Subjects' above to restore an archived subject, or '+ Add Subject'."
                    if archived_count > 0
                    else "No subjects yet. Click '+ Add Subject' to create your first study workspace."
                )
            empty = QLabel(msg)
            empty.setObjectName("sw_hint")
            empty.setWordWrap(True)
            self._grid.addWidget(empty, 0, 0)
            return

        cols = 2
        for idx, info in enumerate(summaries):
            card = self._build_subject_card(info)
            self._grid.addWidget(card, idx // cols, idx % cols)

    def _build_subject_card(self, info: dict) -> QFrame:
        subj: StudySubject = info["subject"]
        is_archived = not subj.is_active
        card = QFrame()
        card.setObjectName("sw_subject_card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(10)

        # Header row: icon + code badge + name + status/archive/restore controls
        top = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon(subj.icon_name or "book", color=subj.color or "#10B981", size=22).pixmap(22, 22))
        top.addWidget(icon_lbl)

        code_lbl = QLabel(subj.subject_code or subj.name[:4].upper())
        code_lbl.setObjectName("sw_code_badge")
        top.addWidget(code_lbl)

        name_lbl = QLabel(subj.name)
        name_lbl.setObjectName("sw_section_title")
        name_lbl.setWordWrap(True)
        top.addWidget(name_lbl, 1)

        if is_archived:
            top.addWidget(make_status_pill("Archived", "warning"))

        edit_btn = QPushButton("Edit")
        edit_btn.setObjectName("sw_secondary_btn")
        edit_btn.clicked.connect(lambda _c=False, s=subj: self._edit_subject(s))
        top.addWidget(edit_btn)

        if is_archived:
            del_btn = QPushButton("Delete Permanently")
            del_btn.setObjectName("sw_danger_btn")
            del_btn.clicked.connect(lambda _c=False, s=subj: self._delete_subject(s))
            top.addWidget(del_btn)
        else:
            archive_btn = QPushButton("Archive")
            archive_btn.setObjectName("sw_secondary_btn")
            archive_btn.setToolTip("Hide from active subjects while keeping all workspace data safe")
            archive_btn.clicked.connect(lambda _c=False, s=subj: self._archive_subject(s))
            top.addWidget(archive_btn)
        cl.addLayout(top)

        if subj.description:
            desc = QLabel(subj.description)
            desc.setObjectName("sw_hint")
            desc.setWordWrap(True)
            cl.addWidget(desc)

        # Real workspace metrics row
        stats_line = (
            f"Questions: {info['questions_completed']}/{info['questions_total']} · "
            f"PDFs: {info['docs_count']} · Notes: {info['notes_count']} · "
            f"Formulas: {info['formulas_count']} · Revision: {info['questions_revision'] + info['mistakes_pending']}"
        )
        stats_lbl = QLabel(stats_line)
        stats_lbl.setObjectName("sw_hint")
        stats_lbl.setWordWrap(True)
        cl.addWidget(stats_lbl)

        # Progress bar
        p_row = QHBoxLayout()
        bar = QProgressBar()
        bar.setMaximum(100)
        bar.setValue(int(info["progress_pct"]))
        bar.setTextVisible(False)
        bar.setMaximumHeight(8)
        p_row.addWidget(bar, 1)
        pct_lbl = QLabel(f"{info['progress_pct']}%")
        pct_lbl.setObjectName("sw_hint")
        p_row.addWidget(pct_lbl)
        cl.addLayout(p_row)

        # Open / Inspect / Restore actions
        btn_row = QHBoxLayout()
        if is_archived:
            restore_btn = QPushButton("Restore Subject")
            restore_btn.setObjectName("sw_primary_btn")
            restore_btn.clicked.connect(lambda _c=False, s=subj: self._restore_subject(s))
            btn_row.addWidget(restore_btn)

            open_btn = QPushButton("Inspect Workspace →")
            open_btn.setObjectName("sw_secondary_btn")
            open_btn.setToolTip("Inspect this archived subject's notes, PDFs, questions & code without restoring")
        else:
            open_btn = QPushButton("Open Workspace →")
            open_btn.setObjectName("sw_primary_btn")
        open_btn.clicked.connect(lambda _c=False, sid=subj.id: self.open_subject(sid))
        btn_row.addWidget(open_btn)

        if subj.workspace_kind == "programming":
            code_btn = QPushButton("Code Practice")
            code_btn.setObjectName("sw_secondary_btn")
            code_btn.clicked.connect(
                lambda _c=False, sid=subj.id: self.open_subject(sid, SubjectWorkspaceView.TAB_CODE)
            )
            btn_row.addWidget(code_btn)
        else:
            practice_btn = QPushButton("Practice")
            practice_btn.setObjectName("sw_secondary_btn")
            practice_btn.clicked.connect(
                lambda _c=False, sid=subj.id: self.open_subject(sid, SubjectWorkspaceView.SECTION_PRACTICE)
            )
            btn_row.addWidget(practice_btn)

        materials_btn = QPushButton("Materials")
        materials_btn.setObjectName("sw_secondary_btn")
        materials_btn.clicked.connect(
            lambda _c=False, sid=subj.id: self.open_subject(sid, SubjectWorkspaceView.SECTION_MATERIALS)
        )
        btn_row.addWidget(materials_btn)
        btn_row.addStretch()
        cl.addLayout(btn_row)
        return card

    def _offer_restore_archived_subject(self, archived: StudySubject) -> bool:
        ans = QMessageBox.question(
            self,
            "Archived Subject Found",
            f"'{archived.name}' already exists as an archived subject with its original ID and saved workspace data.\n\n"
            f"Restore '{archived.name}' instead of creating a duplicate?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Yes,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._restore_subject(archived)
            self.set_subject_filter("active")
            return True
        return False

    def _add_subject(self) -> None:
        dlg = _SubjectDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            subj = dlg.build_subject()
            archived_match = self._repo.find_matching_archived_subject(subj.name, subj.subject_code)
            if archived_match is not None:
                self._offer_restore_archived_subject(archived_match)
                return
            try:
                self._repo.save_study_subject(subj)
                self.set_subject_filter("active")
                self.refresh_dashboard()
            except DuplicateArchivedSubjectError as exc:
                self._offer_restore_archived_subject(exc.subject)
            except Exception as exc:
                QMessageBox.warning(self, "Could not add subject", str(exc))

    def _edit_subject(self, subject: StudySubject) -> None:
        dlg = _SubjectDialog(subject=subject, parent=self)
        res = dlg.exec()
        if dlg.requested_action == "archive":
            self._archive_subject(subject)
            return
        if dlg.requested_action == "restore":
            self._restore_subject(subject)
            return
        if dlg.requested_action == "delete":
            self._delete_subject(subject)
            return
        if res == QDialog.DialogCode.Accepted:
            try:
                updated = dlg.build_subject()
                self._repo.save_study_subject(updated)
                self.refresh_dashboard()
            except DuplicateArchivedSubjectError as exc:
                self._offer_restore_archived_subject(exc.subject)
            except Exception as exc:
                QMessageBox.warning(self, "Could not update subject", str(exc))

    def _archive_subject(self, subject: StudySubject) -> bool:
        if subject.id is None:
            return False
        ans = QMessageBox.question(
            self,
            "Archive Subject?",
            f"Archive '{subject.name}'?\n\n"
            "This hides the subject from active study lists without deleting anything.\n"
            "Its subject ID, topics, PDFs, annotations, notes, questions, coding attempts, formulas, "
            "rough pages, mistakes, and focus sessions stay preserved and can be inspected or restored anytime.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return False
        self._repo.set_study_subject_active(int(subject.id), False)
        if self._active_subject_id == subject.id:
            refreshed = self._repo.get_study_subject(int(subject.id))
            if refreshed is not None:
                self._subject_view.sync_subject_header(refreshed)
        self.refresh_dashboard()
        return True

    def _restore_subject(self, subject: StudySubject) -> bool:
        if subject.id is None:
            return False
        return self._restore_subject_by_id(int(subject.id))

    def _restore_subject_by_id(self, subject_id: int) -> bool:
        ok = self._repo.set_study_subject_active(int(subject_id), True)
        if ok:
            if self._active_subject_id == subject_id:
                refreshed = self._repo.get_study_subject(int(subject_id))
                if refreshed is not None:
                    self._subject_view.sync_subject_header(refreshed)
            self.refresh_dashboard()
        return ok

    def _delete_subject(self, subject: StudySubject) -> bool:
        if subject.id is None:
            return False
        summaries = self._repo.get_all_subjects_workspace_summary(active_only=False)
        info = next((r for r in summaries if r["subject"].id == subject.id), None)
        detail = ""
        if info:
            detail = (
                f"\n\nThis will permanently destroy:\n"
                f"• {info['topics_total']} topic(s)\n"
                f"• {info['notes_count']} note(s)\n"
                f"• {info['docs_count']} uploaded PDF(s) & annotations\n"
                f"• {info['questions_total']} question(s), attachments & code attempts\n"
                f"• {info['formulas_count']} formula(s), {info['rough_pages_count']} rough page(s), {info['mistakes_total']} mistake(s)"
            )
        ans = QMessageBox.warning(
            self,
            "Permanently Delete Subject?",
            f"PERMANENT DELETION CANNOT BE UNDONE.\n\n"
            f"Are you sure you want to permanently erase '{subject.name}' and all of its stored study files?"
            f"{detail}\n\n"
            "If you only want to hide this subject from active study lists, click Cancel and use Archive instead.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            deleted = self._repo.delete_study_subject(int(subject.id))
            if deleted:
                if self._active_subject_id == subject.id:
                    self.show_dashboard()
                else:
                    self.refresh_dashboard()
            return deleted
        return False

    def _on_theme_changed(self, _is_dark: bool) -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        apply_study_workspace_theme(self)
        tm = ThemeManager.instance()
        for idx in range(self._grid.count()):
            w = self._grid.itemAt(idx).widget()
            if w:
                w.style().unpolish(w)
                w.style().polish(w)
        if hasattr(self, "_subject_view"):
            self._subject_view._coding_panel._editor._on_theme_changed(tm.is_dark)
            self._subject_view._rough_panel._canvas.update()
            if self._active_subject_id is not None:
                self._subject_view._formula_panel.reload_formulas()

    def cleanup_handles(self) -> None:
        try:
            ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
        except Exception:
            pass
        if hasattr(self, "_subject_view"):
            self._subject_view.cleanup_handles()

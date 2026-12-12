"""
Student Space — the student's daily study companion.

Four tabs plus a settings view:
  Today              goal and streak, start/run a study session, today's plan
  Timetable          recurring weekly study blocks
  Exams & Deadlines  assignments, exams (with revision topics) and revision tasks
  Insights           planned vs actual this week, trends, subjects, distractions, history
  Settings           (header button) goal, session defaults, blocking rules, archived subjects

Subject notes, PDFs and practice live in the separate Subjects page (ui/pages/study_workspace).
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Optional

from PySide6.QtCore import QDate, QDateTime, QTime, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from database.models import (
    DuplicateArchivedSubjectError,
    StudyBlock,
    StudyExamTopic,
    StudyPlannerTask,
    StudySubject,
)
from database.repository import Repository
from protection.deep_work import DeepWorkController, DeepWorkPhase
from protection.focus_manager import FocusManager, STUDENT_FOCUS_PROFILES
from protection.website_blocker import WebsiteBlocker
from ui.theme import ThemeManager
from ui.widgets.page_header import PageHeader
from ui.widgets.segmented_control import SegmentedControl
from utils.time_format import format_duration


def _dur(seconds: float) -> str:
    """Compact duration that reads well for small values ("0m", "<1m", "25m", "1h 5m")."""
    if seconds <= 0:
        return "0m"
    if seconds < 60:
        return "<1m"
    return format_duration(seconds, compact=True)


STUDY_MODES = (
    ("study", "Study"),
    ("exam_prep", "Exam Preparation"),
    ("online_class", "Online Class"),
    ("revision", "Revision"),
    ("deep_work", "Deep Work"),
    ("reading", "Reading"),
)

WEBSITE_PRESETS = {
    "Social Media": ["instagram.com", "tiktok.com", "twitter.com", "x.com", "facebook.com", "snapchat.com"],
    "Video & Streaming": ["youtube.com", "netflix.com", "twitch.tv", "disneyplus.com", "primevideo.com"],
    "Gaming & Forums": ["reddit.com", "steamcommunity.com", "discord.com", "roblox.com"],
}


class StudentWorkspacePage(QWidget):
    """Student Space: today, timetable, exams & deadlines, insights."""

    def __init__(
        self,
        parent=None,
        repo: Optional[Repository] = None,
        controller: Optional[DeepWorkController] = None,
        navigate_to_focus=None,
        navigate_to_study_workspace=None,
        notifier=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("student_workspace_page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._repo = repo or Repository()
        self._controller = controller or DeepWorkController.instance(self._repo)
        self._navigate_to_focus = navigate_to_focus
        self._navigate_to_study_workspace = navigate_to_study_workspace
        self._notifier = notifier
        self._blocker = WebsiteBlocker()

        self._last_session_message = ""
        self._pending_block_id: Optional[int] = None
        self._pending_block_date: Optional[date] = None

        self._build_ui()
        self._connect_controller()

        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)
        self.on_data_changed()

        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(30_000)
        self._reminder_timer.timeout.connect(self._check_due_reminders)
        self._reminder_timer.start()

    # ------------------------------------------------------------------
    # UI Assembly
    # ------------------------------------------------------------------
    TAB_TODAY = 0
    TAB_TIMETABLE = 1
    TAB_EXAMS = 2
    TAB_INSIGHTS = 3
    VIEW_SETTINGS = 4

    SESSION_PRESETS = (
        # label, work, break, intervals
        ("Quick · 15 min", 15, 3, 1),
        ("Pomodoro · 4 × 25", 25, 5, 4),
        ("Study · 2 × 50", 50, 10, 2),
        ("Deep · 90 min", 90, 15, 1),
    )
    ONBOARDING_PRESETS = {
        "pomodoro_25": (25, 5, 4),
        "standard_50": (50, 10, 2),
        "deepwork_90": (90, 15, 1),
    }

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top_bar = QWidget()
        top_bar.setObjectName("student_top_bar")
        top_layout = QVBoxLayout(top_bar)
        top_layout.setContentsMargins(36, 24, 36, 12)
        top_layout.setSpacing(14)

        self._header = PageHeader(
            "Student Space",
            "Plan your week, run focused study sessions and see how it's going.",
        )
        if self._navigate_to_study_workspace is not None:
            subjects_btn = QPushButton("Subjects")
            subjects_btn.setToolTip("Open notes, PDFs and practice for each subject")
            subjects_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            subjects_btn.clicked.connect(self._navigate_to_study_workspace)
            self._header.add_action(subjects_btn)
        self._settings_btn = QPushButton("Settings")
        self._settings_btn.setToolTip("Session defaults, blocking rules and daily goal")
        self._settings_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._settings_btn.clicked.connect(self.open_settings)
        self._header.add_action(self._settings_btn)
        top_layout.addWidget(self._header)

        segments = [
            ("Today", self.TAB_TODAY),
            ("Timetable", self.TAB_TIMETABLE),
            ("Exams & Deadlines", self.TAB_EXAMS),
            ("Insights", self.TAB_INSIGHTS),
        ]
        self._seg_control = SegmentedControl(segments, default_index=0, parent=self)
        self._seg_control.index_changed.connect(self._on_tab_changed)
        top_layout.addWidget(self._seg_control)
        root.addWidget(top_bar)

        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, 1)

        self._stack.addWidget(self._build_today_tab())       # 0
        self._stack.addWidget(self._build_timetable_tab())   # 1
        self._stack.addWidget(self._build_exams_tab())       # 2
        self._stack.addWidget(self._build_insights_tab())    # 3
        self._stack.addWidget(self._build_settings_view())   # 4
        self._load_session_defaults()

    def _create_scroll_wrapper(self) -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setObjectName("student_workspace_scroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("student_workspace_content")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(36, 16, 36, 32)
        layout.setSpacing(18)
        scroll.setWidget(content)
        return scroll, layout

    @staticmethod
    def _card(spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("student_card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(spacing)
        return card, layout

    @staticmethod
    def _card_heading(layout: QVBoxLayout, title: str, *buttons: QPushButton, hint: str = "") -> None:
        row = QHBoxLayout()
        heading = QLabel(title)
        heading.setObjectName("section_title")
        row.addWidget(heading)
        row.addStretch()
        for button in buttons:
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            row.addWidget(button)
        layout.addLayout(row)
        if hint:
            hint_lbl = QLabel(hint)
            hint_lbl.setObjectName("student_hint")
            hint_lbl.setWordWrap(True)
            layout.addWidget(hint_lbl)

    def _on_tab_changed(self, index: int) -> None:
        self._seg_control.setVisible(True)
        self._stack.setCurrentIndex(index)
        self.on_data_changed()

    def switch_to_tab(self, index: int) -> None:
        if index == self.VIEW_SETTINGS:
            self.open_settings()
            return
        self._seg_control.set_current_index(index)

    def open_settings(self, profile: Optional[str] = None) -> None:
        """Show the settings view; optionally jump to a session type's blocking rules."""
        if profile:
            idx = self._blocker_profile_combo.findData(profile)
            if idx >= 0:
                self._blocker_profile_combo.setCurrentIndex(idx)
        self._seg_control.setVisible(False)
        self._stack.setCurrentIndex(self.VIEW_SETTINGS)
        self.on_data_changed()

    def close_settings(self) -> None:
        self.switch_to_tab(self._seg_control.current_index())

    # ------------------------------------------------------------------
    # TODAY: what to do now
    # ------------------------------------------------------------------
    def _build_today_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Goal + streak
        goal_card, gl = self._card(10)
        goal_top = QHBoxLayout()
        goal_text = QVBoxLayout()
        goal_text.setSpacing(2)
        goal_caption = QLabel("Today's study goal")
        goal_caption.setObjectName("student_hint")
        self._goals_metric_lbl = QLabel("")
        self._goals_metric_lbl.setObjectName("student_goal_metric")
        goal_text.addWidget(goal_caption)
        goal_text.addWidget(self._goals_metric_lbl)
        goal_top.addLayout(goal_text, 1)
        streak_box = QVBoxLayout()
        streak_box.setSpacing(2)
        self._streak_number = QLabel("—")
        self._streak_number.setObjectName("student_streak_number")
        self._streak_number.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._streak_desc = QLabel("")
        self._streak_desc.setObjectName("student_hint")
        self._streak_desc.setAlignment(Qt.AlignmentFlag.AlignRight)
        streak_box.addWidget(self._streak_number)
        streak_box.addWidget(self._streak_desc)
        goal_top.addLayout(streak_box)
        gl.addLayout(goal_top)
        self._goals_primary_progress = QProgressBar()
        self._goals_primary_progress.setFixedHeight(10)
        self._goals_primary_progress.setTextVisible(False)
        gl.addWidget(self._goals_primary_progress)
        self._today_summary = QLabel()
        self._today_summary.setObjectName("student_hint")
        gl.addWidget(self._today_summary)
        self._goals_subject_quotas_layout = QVBoxLayout()
        self._goals_subject_quotas_layout.setSpacing(6)
        gl.addLayout(self._goals_subject_quotas_layout)
        layout.addWidget(goal_card)

        layout.addWidget(self._build_session_card())

        # Today's plan: timetable blocks and deadlines
        plan_card, pl = self._card(8)
        add_task_btn = QPushButton("+ Deadline")
        add_task_btn.clicked.connect(lambda: self._add_planner_task())
        add_block_btn = QPushButton("+ Study block")
        add_block_btn.clicked.connect(lambda: self._add_study_block())
        self._card_heading(pl, "Today's plan", add_block_btn, add_task_btn)
        self._goals_checklist_layout = QVBoxLayout()
        self._goals_checklist_layout.setSpacing(6)
        pl.addLayout(self._goals_checklist_layout)
        layout.addWidget(plan_card)

        recent_card, rl = self._card()
        self._card_heading(rl, "Sessions today")
        self._recent_layout = QVBoxLayout()
        self._recent_layout.setSpacing(4)
        rl.addLayout(self._recent_layout)
        layout.addWidget(recent_card)

        layout.addStretch()
        return scroll

    def _build_session_card(self) -> QFrame:
        card, c_layout = self._card(12)
        c_layout.setContentsMargins(24, 20, 24, 22)

        # --- Setup form (hidden while a session runs) ---
        self._setup_box = QWidget()
        setup = QVBoxLayout(self._setup_box)
        setup.setContentsMargins(0, 0, 0, 0)
        setup.setSpacing(12)

        self._focus_settings_btn = QPushButton("Blocking rules")
        self._focus_settings_btn.setToolTip("Choose which apps stay open and which websites are blocked for this session type")
        self._focus_settings_btn.clicked.connect(self._open_focus_settings)
        self._card_heading(setup, "Start a study session", self._focus_settings_btn)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)

        subject_row = QHBoxLayout()
        self._subject_combo = QComboBox()
        self._subject_combo.setMinimumWidth(160)
        self._subject_combo.setAccessibleName("Subject")
        self._add_subject_btn = QPushButton("+ New")
        self._add_subject_btn.setToolTip("Add a subject")
        self._add_subject_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._add_subject_btn.clicked.connect(self._add_subject)
        subject_row.addWidget(self._subject_combo, 1)
        subject_row.addWidget(self._add_subject_btn)
        form.addWidget(QLabel("Subject"), 0, 0)
        form.addLayout(subject_row, 0, 1)

        self._mode_combo = QComboBox()
        self._mode_combo.setAccessibleName("Session type")
        for key, label in STUDY_MODES:
            self._mode_combo.addItem(label, key)
        self._mode_combo.currentIndexChanged.connect(self._update_next_profile_hint)
        form.addWidget(QLabel("Type"), 0, 2)
        form.addWidget(self._mode_combo, 0, 3)

        self._objective_edit = QLineEdit()
        self._objective_edit.setPlaceholderText("What will you work on? e.g. Chapter 3 exercises")
        self._objective_edit.setAccessibleName("Session objective")
        self._objective_edit.returnPressed.connect(self._start_session)
        form.addWidget(QLabel("Goal"), 1, 0)
        form.addWidget(self._objective_edit, 1, 1, 1, 3)
        setup.addLayout(form)

        # Length presets as one-click chips; exact timing hidden behind "Custom".
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self._preset_buttons: list[QPushButton] = []
        for label, wm, bm, iv in self.SESSION_PRESETS:
            button = QPushButton(label)
            button.setObjectName("student_chip")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.clicked.connect(lambda _c=False, w=wm, b=bm, i=iv: self._apply_focus_preset(w, b, i))
            self._preset_buttons.append(button)
            chips.addWidget(button)
        self._custom_timing_btn = QPushButton("Custom")
        self._custom_timing_btn.setObjectName("student_chip")
        self._custom_timing_btn.setCheckable(True)
        self._custom_timing_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._custom_timing_btn.toggled.connect(self._set_custom_timing_visible)
        chips.addWidget(self._custom_timing_btn)
        chips.addStretch()
        setup.addLayout(chips)

        self._custom_timing_box = QWidget()
        timing = QHBoxLayout(self._custom_timing_box)
        timing.setContentsMargins(0, 0, 0, 0)
        timing.setSpacing(10)
        self._work_minutes = self._spinbox(1, 180, 25, " min")
        self._break_minutes = self._spinbox(1, 30, 5, " min")
        self._intervals = self._spinbox(1, 8, 1, " rounds")
        for caption, spin in (("Focus", self._work_minutes), ("Break", self._break_minutes), ("Rounds", self._intervals)):
            timing.addWidget(QLabel(caption))
            timing.addWidget(spin)
            spin.valueChanged.connect(self._update_timing_summary)
        timing.addStretch()
        self._custom_timing_box.setVisible(False)
        setup.addWidget(self._custom_timing_box)

        start_row = QHBoxLayout()
        self._start_btn = QPushButton("Start session")
        self._start_btn.setObjectName("primary_action")
        self._start_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._start_btn.clicked.connect(self._start_session)
        start_row.addWidget(self._start_btn)
        self._timing_summary = QLabel("")
        self._timing_summary.setObjectName("student_hint")
        start_row.addSpacing(8)
        start_row.addWidget(self._timing_summary, 1)
        setup.addLayout(start_row)
        c_layout.addWidget(self._setup_box)

        # --- Live session (shown only while a session runs) ---
        self._active_frame = QFrame()
        self._active_frame.setObjectName("student_active_frame")
        active_layout = QVBoxLayout(self._active_frame)
        active_layout.setContentsMargins(18, 14, 18, 14)
        active_layout.setSpacing(8)
        self._active_title = QLabel("No study session active")
        self._active_title.setObjectName("student_active_title")
        self._active_countdown = QLabel("")
        self._active_countdown.setObjectName("student_countdown")
        self._active_progress = QProgressBar()
        self._active_progress.setTextVisible(False)
        self._active_progress.setFixedHeight(8)
        active_layout.addWidget(self._active_title)
        active_layout.addWidget(self._active_countdown)
        active_layout.addWidget(self._active_progress)

        active_buttons = QHBoxLayout()
        self._pause_btn = QPushButton("Pause")
        self._pause_btn.clicked.connect(self._toggle_pause)
        self._finish_btn = QPushButton("Finish early")
        self._finish_btn.setToolTip("End now and save the time you focused")
        self._finish_btn.clicked.connect(self._finish_early)
        self._cancel_btn = QPushButton("Cancel session")
        self._cancel_btn.clicked.connect(self._cancel_session)
        for button in (self._pause_btn, self._finish_btn, self._cancel_btn):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            active_buttons.addWidget(button)
        active_buttons.addStretch()
        active_layout.addLayout(active_buttons)
        c_layout.addWidget(self._active_frame)

        # Status line shared by both states (hints, errors, live phase).
        self._active_status = QLabel("")
        self._active_status.setObjectName("student_hint")
        self._active_status.setWordWrap(True)
        c_layout.addWidget(self._active_status)
        return card

    def _apply_focus_preset(self, work: int, brk: int, intervals: int) -> None:
        self._work_minutes.setValue(work)
        self._break_minutes.setValue(brk)
        self._intervals.setValue(intervals)
        self._update_timing_summary()

    def _set_custom_timing_visible(self, visible: bool) -> None:
        self._custom_timing_box.setVisible(visible)
        self._update_timing_summary()

    def _update_timing_summary(self, *_args) -> None:
        if not hasattr(self, "_timing_summary"):
            return
        work, brk, rounds = self._work_minutes.value(), self._break_minutes.value(), self._intervals.value()
        current = (work, brk, rounds)
        matched = False
        for button, (_label, wm, bm, iv) in zip(self._preset_buttons, self.SESSION_PRESETS):
            is_match = (wm, bm, iv) == current and not self._custom_timing_btn.isChecked()
            button.setChecked(is_match)
            matched = matched or is_match
        if not matched and not self._custom_timing_btn.isChecked():
            self._custom_timing_btn.blockSignals(True)
            self._custom_timing_btn.setChecked(True)
            self._custom_timing_btn.blockSignals(False)
            self._custom_timing_box.setVisible(True)
        total_min = work * rounds + brk * max(0, rounds - 1)
        ends = (datetime.now() + timedelta(minutes=total_min)).strftime("%H:%M")
        if rounds == 1:
            text = f"{work} min of focus"
        else:
            text = f"{rounds} × {work} min focus with {brk} min breaks"
        self._timing_summary.setText(f"{text} · ends around {ends}")

    # ------------------------------------------------------------------
    # TIMETABLE
    # ------------------------------------------------------------------
    def _build_timetable_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()
        card, tt_layout = self._card()
        add_tt_btn = QPushButton("+ Add study block")
        add_tt_btn.clicked.connect(lambda: self._add_study_block())
        self._card_heading(
            tt_layout, "Weekly timetable", add_tt_btn,
            hint="Recurring study blocks repeat every week. Start today's blocks from here or from Today.",
        )
        self._timetable_layout = QVBoxLayout()
        self._timetable_layout.setSpacing(7)
        tt_layout.addLayout(self._timetable_layout)
        layout.addWidget(card)
        layout.addStretch()
        return scroll

    # ------------------------------------------------------------------
    # EXAMS & DEADLINES
    # ------------------------------------------------------------------
    def _build_exams_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()
        card, dl_layout = self._card()
        add_dl_btn = QPushButton("+ Add deadline")
        add_dl_btn.clicked.connect(lambda: self._add_planner_task())
        self._card_heading(
            dl_layout, "Assignments, exams and revision", add_dl_btn,
            hint="For exams, use Topics to list chapters and tick them off as you revise.",
        )
        self._planner_tasks_layout = QVBoxLayout()
        self._planner_tasks_layout.setSpacing(7)
        dl_layout.addLayout(self._planner_tasks_layout)
        layout.addWidget(card)
        layout.addStretch()
        return scroll

    # ------------------------------------------------------------------
    # INSIGHTS: planned vs actual, trends, history
    # ------------------------------------------------------------------
    def _build_insights_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # This week: planned vs actual
        week_card, wl = self._card(10)
        self._card_heading(wl, "This week")
        self._weekly_summary = QLabel()
        self._weekly_summary.setObjectName("student_weekly_summary")
        self._weekly_summary.setWordWrap(True)
        wl.addWidget(self._weekly_summary)
        self._weekly_trend_layout = QVBoxLayout()
        self._weekly_trend_layout.setSpacing(5)
        wl.addLayout(self._weekly_trend_layout)
        self._weekly_breakdown_layout = QVBoxLayout()
        self._weekly_breakdown_layout.setSpacing(4)
        wl.addLayout(self._weekly_breakdown_layout)
        layout.addWidget(week_card)

        # Longer range
        range_card, kc_layout = self._card(12)
        self._analytics_range_combo = QComboBox()
        self._analytics_range_combo.setAccessibleName("Insights time period")
        self._analytics_range_combo.addItem("Last 7 days", 7)
        self._analytics_range_combo.addItem("Last 14 days", 14)
        self._analytics_range_combo.addItem("Last 30 days", 30)
        self._analytics_range_combo.addItem("Last 90 days", 90)
        self._analytics_range_combo.currentIndexChanged.connect(lambda _: self._populate_analytics())
        heading_row = QHBoxLayout()
        heading = QLabel("Overview")
        heading.setObjectName("section_title")
        heading_row.addWidget(heading)
        heading_row.addStretch()
        heading_row.addWidget(self._analytics_range_combo)
        kc_layout.addLayout(heading_row)
        self._analytics_kpi_grid = QGridLayout()
        self._analytics_kpi_grid.setSpacing(14)
        kc_layout.addLayout(self._analytics_kpi_grid)
        self._analytics_trend_layout = QVBoxLayout()
        self._analytics_trend_layout.setSpacing(6)
        kc_layout.addLayout(self._analytics_trend_layout)
        layout.addWidget(range_card)

        two_col = QHBoxLayout()
        two_col.setSpacing(18)
        sb_card, sbc_layout = self._card(10)
        self._card_heading(sbc_layout, "Time by subject")
        self._analytics_subject_layout = QVBoxLayout()
        self._analytics_subject_layout.setSpacing(8)
        sbc_layout.addLayout(self._analytics_subject_layout)
        sbc_layout.addStretch()
        two_col.addWidget(sb_card, 1)
        da_card, dac_layout = self._card(10)
        self._card_heading(dac_layout, "Distractions blocked")
        self._analytics_distraction_layout = QVBoxLayout()
        self._analytics_distraction_layout.setSpacing(6)
        dac_layout.addLayout(self._analytics_distraction_layout)
        dac_layout.addStretch()
        two_col.addWidget(da_card, 1)
        layout.addLayout(two_col)

        layout.addWidget(self._build_history_card())
        layout.addStretch()
        return scroll

    def _build_history_card(self) -> QFrame:
        card, hc_layout = self._card(10)
        self._card_heading(hc_layout, "Session history")
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self._history_subject_combo = QComboBox()
        self._history_subject_combo.setAccessibleName("Filter history by subject")
        self._history_subject_combo.addItem("All subjects", None)
        self._history_subject_combo.currentIndexChanged.connect(lambda _: self._populate_history())
        self._history_mode_combo = QComboBox()
        self._history_mode_combo.setAccessibleName("Filter history by session type")
        self._history_mode_combo.addItem("All types", None)
        for k, v in STUDY_MODES:
            self._history_mode_combo.addItem(v, k)
        self._history_mode_combo.currentIndexChanged.connect(lambda _: self._populate_history())
        self._history_status_combo = QComboBox()
        self._history_status_combo.setAccessibleName("Filter history by result")
        self._history_status_combo.addItem("Any result", None)
        self._history_status_combo.addItem("Completed", "completed")
        self._history_status_combo.addItem("Finished early", "finished_early")
        self._history_status_combo.addItem("Cancelled", "cancelled")
        self._history_status_combo.currentIndexChanged.connect(lambda _: self._populate_history())
        for combo in (self._history_subject_combo, self._history_mode_combo, self._history_status_combo):
            filters.addWidget(combo)
        filters.addStretch()
        hc_layout.addLayout(filters)
        self._history_summary_lbl = QLabel()
        self._history_summary_lbl.setObjectName("student_hint")
        hc_layout.addWidget(self._history_summary_lbl)
        self._history_sessions_layout = QVBoxLayout()
        self._history_sessions_layout.setSpacing(8)
        hc_layout.addLayout(self._history_sessions_layout)
        return card

    # ------------------------------------------------------------------
    # SETTINGS (opened from the header, not a tab)
    # ------------------------------------------------------------------
    def _build_settings_view(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        top = QHBoxLayout()
        title = QLabel("Student Space settings")
        title.setObjectName("section_title")
        top.addWidget(title)
        top.addStretch()
        done_btn = QPushButton("Done")
        done_btn.setObjectName("primary_action")
        done_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        done_btn.clicked.connect(self.close_settings)
        top.addWidget(done_btn)
        layout.addLayout(top)

        # Goal and defaults
        d_card, dc_layout = self._card()
        self._card_heading(dc_layout, "Goal and session defaults", hint="Used every time you open Student Space.")
        form = QFormLayout()
        form.setSpacing(10)
        self._settings_goal_spin = self._spinbox(15, 1440, 180, " min")
        self._settings_goal_spin.setSingleStep(15)
        form.addRow("Daily study goal", self._settings_goal_spin)
        self._settings_mode_combo = QComboBox()
        for k, v in STUDY_MODES:
            self._settings_mode_combo.addItem(v, k)
        form.addRow("Session type", self._settings_mode_combo)
        self._settings_work_spin = self._spinbox(5, 180, 25, " min")
        form.addRow("Focus length", self._settings_work_spin)
        self._settings_break_spin = self._spinbox(1, 60, 5, " min")
        form.addRow("Break length", self._settings_break_spin)
        dc_layout.addLayout(form)

        self._settings_strict_cb = QCheckBox("Use Strict Focus (ending a session early needs your PIN)")
        dc_layout.addWidget(self._settings_strict_cb)
        self._settings_notify_cb = QCheckBox("Notify me when each focus round or break starts")
        dc_layout.addWidget(self._settings_notify_cb)
        layout.addWidget(d_card)

        self._build_blocking_rules_cards(layout)

        # Archived subjects
        res_card, rc_layout = self._card(10)
        self._card_heading(
            rc_layout, "Archived subjects",
            hint="Archived subjects keep all their sessions and materials. Restore any of them here.",
        )
        self._archived_subjects_layout = QVBoxLayout()
        self._archived_subjects_layout.setSpacing(6)
        rc_layout.addLayout(self._archived_subjects_layout)
        res_btn = QPushButton("Restore several…")
        res_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        res_btn.clicked.connect(self._restore_archived_subjects)
        rc_layout.addWidget(res_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(res_card)

        layout.addStretch()
        return scroll

    def _build_blocking_rules_cards(self, layout: QVBoxLayout) -> None:
        card, ac_layout = self._card(12)
        self._card_heading(
            ac_layout, "Blocking rules",
            hint="Each session type has its own rules. During a session only the allowed apps stay open, "
                 "and the blocked websites can't be opened.",
        )
        prof_row = QHBoxLayout()
        prof_row.addWidget(QLabel("Session type"))
        self._blocker_profile_combo = QComboBox()
        self._blocker_profile_combo.setMinimumWidth(200)
        for key, name in STUDENT_FOCUS_PROFILES.items():
            self._blocker_profile_combo.addItem(name, key)
        self._blocker_profile_combo.currentIndexChanged.connect(self._on_blocker_profile_changed)
        prof_row.addWidget(self._blocker_profile_combo)
        prof_row.addStretch()
        ac_layout.addLayout(prof_row)

        app_row = QHBoxLayout()
        app_heading = QLabel("Allowed apps")
        app_heading.setObjectName("student_subject_name")
        app_row.addWidget(app_heading)
        app_row.addStretch()
        auto_detect_btn = QPushButton("Suggest apps")
        auto_detect_btn.setToolTip("Add installed study apps such as your editor, browser and PDF reader")
        auto_detect_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        auto_detect_btn.clicked.connect(self._auto_detect_apps)
        app_row.addWidget(auto_detect_btn)
        add_app_btn = QPushButton("+ Add app")
        add_app_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_app_btn.clicked.connect(self._add_allowed_app)
        app_row.addWidget(add_app_btn)
        ac_layout.addLayout(app_row)
        self._blocker_apps_layout = QVBoxLayout()
        self._blocker_apps_layout.setSpacing(6)
        ac_layout.addLayout(self._blocker_apps_layout)

        ac_layout.addSpacing(6)
        web_row = QHBoxLayout()
        web_heading = QLabel("Blocked websites")
        web_heading.setObjectName("student_subject_name")
        web_row.addWidget(web_heading)
        web_row.addStretch()
        add_web_btn = QPushButton("+ Add website")
        add_web_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_web_btn.clicked.connect(self._add_blocked_website)
        web_row.addWidget(add_web_btn)
        ac_layout.addLayout(web_row)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Quick add:"))
        for pname, pdomains in WEBSITE_PRESETS.items():
            pbtn = QPushButton(pname)
            pbtn.setObjectName("student_chip")
            pbtn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            pbtn.clicked.connect(lambda _c=False, doms=pdomains: self._add_preset_websites(doms))
            preset_row.addWidget(pbtn)
        preset_row.addStretch()
        ac_layout.addLayout(preset_row)
        self._blocker_web_layout = QVBoxLayout()
        self._blocker_web_layout.setSpacing(6)
        ac_layout.addLayout(self._blocker_web_layout)
        layout.addWidget(card)

    # ------------------------------------------------------------------
    # Persisted goal & defaults
    # ------------------------------------------------------------------
    def _daily_goal_minutes(self, subjects: Optional[list[StudySubject]] = None) -> int:
        # Legacy key from the old "Set Target" dialog wins, then the onboarding goal.
        for key in ("student_daily_target_minutes", "daily_study_goal_minutes"):
            stored = self._repo.get_setting(key)
            if stored and stored.isdigit() and int(stored) > 0:
                return int(stored)
        return sum(s.daily_target_minutes for s in (subjects or [])) or 120

    def _setting_int(self, key: str, default: int) -> int:
        stored = self._repo.get_setting(key)
        return int(stored) if stored and stored.isdigit() else default

    def _load_session_defaults(self) -> None:
        """Load saved defaults into the settings view and the session form."""
        preset = self.ONBOARDING_PRESETS.get(self._repo.get_setting("preferred_focus_preset") or "", (25, 5, 4))
        work = self._setting_int("student_default_work_min", preset[0])
        brk = self._setting_int("student_default_break_min", preset[1])
        rounds = self._setting_int("student_default_rounds", preset[2])
        mode = self._repo.get_setting("student_default_mode") or "study"

        widgets = (
            self._settings_goal_spin, self._settings_mode_combo, self._settings_work_spin,
            self._settings_break_spin, self._settings_strict_cb, self._settings_notify_cb,
        )
        for widget in widgets:
            widget.blockSignals(True)
        self._settings_goal_spin.setValue(self._daily_goal_minutes(self._repo.get_study_subjects(active_only=True)))
        self._settings_mode_combo.setCurrentIndex(max(0, self._settings_mode_combo.findData(mode)))
        self._settings_work_spin.setValue(work)
        self._settings_break_spin.setValue(brk)
        self._settings_strict_cb.setChecked(self._repo.get_setting("student_strict_default") == "1")
        self._settings_notify_cb.setChecked(self._repo.get_setting("student_notify_transitions") != "0")
        for widget in widgets:
            widget.blockSignals(False)

        self._settings_goal_spin.valueChanged.connect(self._save_daily_goal)
        self._settings_mode_combo.currentIndexChanged.connect(self._save_session_defaults)
        self._settings_work_spin.valueChanged.connect(self._save_session_defaults)
        self._settings_break_spin.valueChanged.connect(self._save_session_defaults)
        self._settings_strict_cb.toggled.connect(
            lambda chk: self._repo.set_setting("student_strict_default", "1" if chk else "0")
        )
        self._settings_notify_cb.toggled.connect(
            lambda chk: self._repo.set_setting("student_notify_transitions", "1" if chk else "0")
        )

        self._mode_combo.setCurrentIndex(max(0, self._mode_combo.findData(mode)))
        self._apply_focus_preset(work, brk, rounds)

    def _save_daily_goal(self, minutes: int) -> None:
        self._repo.set_setting("student_daily_target_minutes", str(minutes))
        self._repo.set_setting("daily_study_goal_minutes", str(minutes))

    def _save_session_defaults(self, *_args) -> None:
        mode = str(self._settings_mode_combo.currentData())
        work, brk = self._settings_work_spin.value(), self._settings_break_spin.value()
        self._repo.set_setting("student_default_mode", mode)
        self._repo.set_setting("student_default_work_min", str(work))
        self._repo.set_setting("student_default_break_min", str(brk))
        if not self._controller.is_active:
            self._mode_combo.setCurrentIndex(max(0, self._mode_combo.findData(mode)))
            self._apply_focus_preset(work, brk, self._intervals.value())

    def _set_daily_goal(self) -> None:
        self.open_settings()
        self._settings_goal_spin.setFocus()

    @property
    def current_blocker_profile(self) -> str:
        data = self._blocker_profile_combo.currentData()
        return str(data) if data else "study"

    def _on_blocker_profile_changed(self) -> None:
        self._populate_blocker_apps()
        self._populate_blocker_websites()

    def _populate_blocker_apps(self) -> None:
        self._clear_layout(self._blocker_apps_layout)
        mode = self.current_blocker_profile
        apps = self._controller.focus_manager.get_mode_apps(mode)

        if not apps:
            empty = QLabel("No allowed apps yet. Use 'Suggest apps' or '+ Add app'.")
            empty.setObjectName("student_hint")
            self._blocker_apps_layout.addWidget(empty)
            return

        for app_name in sorted(apps):
            row = QHBoxLayout()
            lbl = QLabel(f"✔  {app_name}")
            lbl.setObjectName("student_session_row")
            lbl.setWordWrap(True)
            row.addWidget(lbl, 1)

            del_btn = QPushButton("Remove")
            del_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            del_btn.clicked.connect(lambda _c=False, a=app_name: self._remove_allowed_app(a))
            row.addWidget(del_btn)
            self._blocker_apps_layout.addLayout(row)

    def _add_allowed_app(self) -> None:
        mode = self.current_blocker_profile
        text, ok = QInputDialog.getText(
            self, "Allow Application", "Enter executable process name (e.g. code.exe, notion.exe, word.exe):"
        )
        if ok and text.strip():
            clean = text.strip().lower()
            if not clean.endswith(".exe"):
                clean += ".exe"
            current = self._controller.focus_manager.get_mode_apps(mode)
            if clean not in current:
                current.append(clean)
                self._controller.focus_manager.save_mode_apps(mode, current)
                self._populate_blocker_apps()

    def _auto_detect_apps(self) -> None:
        mode = self.current_blocker_profile
        suggested = self._controller.focus_manager.suggest_mode_apps(mode)
        current = self._controller.focus_manager.get_mode_apps(mode)
        added = 0
        for s in suggested:
            if s not in current:
                current.append(s)
                added += 1
        self._controller.focus_manager.save_mode_apps(mode, current)
        self._populate_blocker_apps()
        QMessageBox.information(self, "Suggest apps", f"Added {added} study app(s) to {STUDENT_FOCUS_PROFILES.get(mode, mode)}.")

    def _remove_allowed_app(self, app_name: str) -> None:
        mode = self.current_blocker_profile
        current = self._controller.focus_manager.get_mode_apps(mode)
        if app_name in current:
            current.remove(app_name)
            self._controller.focus_manager.save_mode_apps(mode, current)
            self._populate_blocker_apps()

    def _populate_blocker_websites(self) -> None:
        self._clear_layout(self._blocker_web_layout)
        mode = self.current_blocker_profile
        sites = self._controller.focus_manager.get_mode_websites(mode)

        if not sites:
            empty = QLabel("No websites blocked for this profile. Use a preset pack or click '+ Add Domain'.")
            empty.setObjectName("student_hint")
            self._blocker_web_layout.addWidget(empty)
            return

        for domain in sorted(sites):
            row = QHBoxLayout()
            lbl = QLabel(f"🚫  {domain}")
            lbl.setObjectName("student_session_row")
            lbl.setWordWrap(True)
            row.addWidget(lbl, 1)

            del_btn = QPushButton("Unblock")
            del_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            del_btn.clicked.connect(lambda _c=False, d=domain: self._remove_blocked_website(d))
            row.addWidget(del_btn)
            self._blocker_web_layout.addLayout(row)

    def _add_blocked_website(self) -> None:
        mode = self.current_blocker_profile
        text, ok = QInputDialog.getText(
            self, "Block Website", "Enter website domain (e.g. reddit.com, instagram.com, youtube.com):"
        )
        if ok and text.strip():
            self._controller.focus_manager.add_mode_website(mode, text.strip())
            self._populate_blocker_websites()

    def _add_preset_websites(self, domains: list[str]) -> None:
        mode = self.current_blocker_profile
        current = self._controller.focus_manager.get_mode_websites(mode)
        for d in domains:
            cleaned = self._blocker.clean_domain(d)
            if cleaned and cleaned not in current:
                current.append(cleaned)
        self._controller.focus_manager.save_mode_websites(mode, current)
        self._populate_blocker_websites()

    def _remove_blocked_website(self, domain: str) -> None:
        mode = self.current_blocker_profile
        self._controller.focus_manager.remove_mode_website(mode, domain)
        self._populate_blocker_websites()

    def _populate_analytics(self) -> None:
        days = int(self._analytics_range_combo.currentData() or 7)
        today = date.today()
        start_date = today - timedelta(days=days - 1)
        sessions = self._repo.get_student_study_sessions_for_range(start_date, today)

        # KPIs
        self._clear_layout(self._analytics_kpi_grid)
        total_work = sum(s.actual_work_s for s in sessions)
        completed = sum(s.status == "completed" for s in sessions)
        rate = f"{(completed / len(sessions) * 100):.0f}%" if sessions else "0%"
        avg = (total_work / len(sessions)) if sessions else 0

        distractions = 0
        for s in sessions:
            try:
                entries = json.loads(s.distractions_json or "[]")
                distractions += sum(int(e.get("count", 0)) for e in entries)
            except Exception:
                pass

        kpi_data = [
            (_dur(total_work), "total focus"),
            (str(len(sessions)), "sessions"),
            (rate, "completion rate"),
            (_dur(avg), "avg length"),
            (str(distractions), "distractions blocked"),
        ]
        for col, (val, cap) in enumerate(kpi_data):
            cell = QVBoxLayout()
            v_lbl = QLabel(val)
            v_lbl.setObjectName("student_today_summary")
            c_lbl = QLabel(cap.upper())
            c_lbl.setObjectName("student_hint")
            cell.addWidget(v_lbl)
            cell.addWidget(c_lbl)
            self._analytics_kpi_grid.addLayout(cell, 0, col)

        # Trends
        self._clear_layout(self._analytics_trend_layout)
        daily_secs: dict[date, float] = {}
        for s in sessions:
            d = s.started_at.date()
            daily_secs[d] = daily_secs.get(d, 0.0) + s.actual_work_s

        max_s = max(daily_secs.values(), default=0.0)
        curr = start_date
        while curr <= today:
            row = QHBoxLayout()
            d_lbl = QLabel(curr.strftime("%a %d %b"))
            d_lbl.setFixedWidth(85)
            s_val = daily_secs.get(curr, 0.0)

            bar = QProgressBar()
            bar.setFixedHeight(8)
            bar.setTextVisible(False)
            bar.setMaximum(100)
            bar.setValue(int(s_val / max_s * 100) if max_s else 0)

            t_lbl = QLabel(_dur(s_val))
            t_lbl.setFixedWidth(70)
            t_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)

            row.addWidget(d_lbl)
            row.addWidget(bar, 1)
            row.addWidget(t_lbl)
            self._analytics_trend_layout.addLayout(row)
            curr += timedelta(days=1)

        # Subjects
        self._clear_layout(self._analytics_subject_layout)
        stats = self._repo.get_study_subject_stats(start_date, today, active_only=False)
        active_stats = [r for r in stats if r["actual_work_s"] > 0]
        active_stats.sort(key=lambda r: r["actual_work_s"], reverse=True)
        tot = sum(r["actual_work_s"] for r in active_stats) or 1.0

        if not active_stats:
            self._analytics_subject_layout.addWidget(QLabel("No study time recorded by subject."))
        else:
            for r in active_stats:
                pct = int(r["actual_work_s"] / tot * 100)
                box = QVBoxLayout()
                top = QHBoxLayout()
                top.addWidget(QLabel(r["name"]))
                top.addStretch()
                top.addWidget(QLabel(f"{_dur(r['actual_work_s'])} ({pct}%)"))
                box.addLayout(top)
                bar = QProgressBar()
                bar.setFixedHeight(6)
                bar.setTextVisible(False)
                bar.setValue(pct)
                box.addWidget(bar)
                self._analytics_subject_layout.addLayout(box)

        # Distractions
        self._clear_layout(self._analytics_distraction_layout)
        dist_counts: dict[str, int] = {}
        for s in sessions:
            try:
                entries = json.loads(s.distractions_json or "[]")
                for e in entries:
                    proc = str(e.get("process_name", "")).strip().lower()
                    if proc:
                        dist_counts[proc] = dist_counts.get(proc, 0) + int(e.get("count", 0))
            except Exception:
                pass
        if not dist_counts:
            self._analytics_distraction_layout.addWidget(QLabel("No distractions blocked in this period. Great job!"))
        else:
            top_dist = sorted(dist_counts.items(), key=lambda x: x[1], reverse=True)[:6]
            max_c = top_dist[0][1] if top_dist else 1
            for proc, cnt in top_dist:
                row = QHBoxLayout()
                row.addWidget(QLabel(proc), 1)
                row.addWidget(QLabel(f"{cnt} blocked"))
                self._analytics_distraction_layout.addLayout(row)

    def _populate_history(self) -> None:
        self._clear_layout(self._history_sessions_layout)
        today = date.today()
        start = today - timedelta(days=180)
        sessions = self._repo.get_student_study_sessions_for_range(start, today)

        sub_id = self._history_subject_combo.currentData()
        mode_val = self._history_mode_combo.currentData()
        status_val = self._history_status_combo.currentData()

        filtered = [
            s for s in sessions
            if (sub_id is None or s.subject_id == sub_id)
            and (mode_val is None or s.study_mode == mode_val)
            and (status_val is None or s.status == status_val)
        ]
        filtered.sort(key=lambda s: s.started_at, reverse=True)

        tot_s = sum(s.actual_work_s for s in filtered)
        self._history_summary_lbl.setText(
            f"Showing {len(filtered)} session(s) · {_dur(tot_s)} total focused"
        )

        if not filtered:
            self._history_sessions_layout.addWidget(QLabel("No matching sessions found."))
            return

        subjects = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}
        for sess in filtered[:25]:
            frame = QFrame()
            frame.setObjectName("student_subject_row")
            fl = QVBoxLayout(frame)
            fl.setContentsMargins(14, 10, 14, 10)
            fl.setSpacing(4)

            top = QHBoxLayout()
            goal_lbl = QLabel(sess.goal or "Focus Session")
            goal_lbl.setObjectName("student_subject_name")
            top.addWidget(goal_lbl)

            sub_name = subjects.get(sess.subject_id)
            if sub_name:
                top.addWidget(QLabel(f"[{sub_name}]"))
            top.addStretch()
            top.addWidget(QLabel(sess.status.replace("_", " ").upper()))
            top.addWidget(QLabel(sess.started_at.strftime("%a %d %b, %H:%M")))
            fl.addLayout(top)

            details = QLabel(
                f"Focused: {_dur(sess.actual_work_s)} / {_dur(sess.target_work_s)}  •  "
                f"Intervals: {sess.intervals_completed}/{sess.total_intervals}  •  "
                f"Mode: {sess.study_mode or 'study'}"
            )
            details.setObjectName("student_hint")
            fl.addWidget(details)

            self._history_sessions_layout.addWidget(frame)

    def _populate_archived_subjects(self) -> None:
        if not hasattr(self, "_archived_subjects_layout"):
            return
        self._clear_layout(self._archived_subjects_layout)
        archived = [s for s in self._repo.get_study_subjects(active_only=False) if not s.is_active]
        if not archived:
            empty = QLabel("No archived subjects.")
            empty.setObjectName("student_hint")
            self._archived_subjects_layout.addWidget(empty)
            return

        for subj in archived:
            row = QFrame()
            row.setObjectName("student_subject_row")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            name_lbl = QLabel(subj.name)
            name_lbl.setObjectName("student_subject_name")
            rl.addWidget(name_lbl, 1)

            restore_one_btn = QPushButton("Restore")
            restore_one_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            restore_one_btn.clicked.connect(
                lambda _checked=False, sid=subj.id: self._restore_single_subject(sid)
            )
            rl.addWidget(restore_one_btn)
            self._archived_subjects_layout.addWidget(row)

    def _restore_single_subject(self, subject_id: int) -> None:
        subj = self._repo.get_study_subject(subject_id)
        if subj is None:
            return
        self._repo.set_study_subject_active(subject_id, True)
        self.on_data_changed()
        QMessageBox.information(self, "Subject Restored", f"Restored '{subj.name}' with all saved data.")

    def _restore_archived_subjects(self) -> None:
        archived = [s for s in self._repo.get_study_subjects(active_only=False) if not s.is_active]
        if not archived:
            QMessageBox.information(self, "Restore", "No archived subjects to restore.")
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("Restore Archived Subjects")
        dlg.setMinimumWidth(380)
        dl = QVBoxLayout(dlg)
        dl.addWidget(QLabel("Select which archived subjects to restore:"))

        checks: list[tuple[QCheckBox, StudySubject]] = []
        for s in archived:
            cb = QCheckBox(s.name)
            cb.setChecked(len(archived) == 1)
            dl.addWidget(cb)
            checks.append((cb, s))

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Restore Selected")
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        dl.addWidget(btns)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        chosen = [s for cb, s in checks if cb.isChecked()]
        if not chosen:
            QMessageBox.information(self, "Restore", "No archived subjects were selected.")
            return
        for s in chosen:
            if s.id is not None:
                self._repo.set_study_subject_active(int(s.id), True)
        self.on_data_changed()
        QMessageBox.information(self, "Restore", f"Restored {len(chosen)} archived subject(s).")

    # ------------------------------------------------------------------
    # Data Refresh & Synchronization
    # ------------------------------------------------------------------
    def on_data_changed(self) -> None:
        today = date.today()
        subjects = self._repo.get_study_subjects(active_only=True)
        stats = self._repo.get_study_subject_stats(today, today)
        by_id = {row["id"]: row for row in stats}
        sessions = self._repo.get_student_study_sessions_for_range(today, today)
        total_seconds = sum(session.actual_work_s for session in sessions)
        completed = sum(session.status == "completed" for session in sessions)
        if sessions:
            session_noun = "session" if len(sessions) == 1 else "sessions"
            self._today_summary.setText(f"{len(sessions)} {session_noun} today · {completed} completed")
        else:
            self._today_summary.setText("No sessions yet today. Pick a length below and press Start.")

        self._update_streak()
        self._populate_student_insights(today)
        self._reload_subject_combo(subjects)
        self._populate_timetable()
        self._populate_planner_tasks()
        self._populate_recent_sessions(sessions, subjects)
        self._update_active_session()
        self._populate_blocker_apps()
        self._populate_blocker_websites()
        self._populate_goals(total_seconds, subjects, by_id)
        self._populate_analytics()
        self._populate_history()
        self._populate_archived_subjects()

    def _update_streak(self) -> None:
        """Consecutive days with a finished session, ending today or yesterday.

        Today only counts once a session is finished, so a streak built up to
        yesterday is still shown (not reset to 0) before the first session today.
        """
        today = date.today()
        sessions = self._repo.get_student_study_sessions_for_range(today - timedelta(days=365), today)
        study_days = {
            s.started_at.date() for s in sessions if s.status in ("completed", "finished_early")
        }
        studied_today = today in study_days
        day = today if studied_today else today - timedelta(days=1)
        streak = 0
        while day in study_days:
            streak += 1
            day -= timedelta(days=1)

        self._streak_number.setText(f"{streak}-day streak" if streak else "No streak yet")
        if streak == 0:
            self._streak_desc.setText("Finish a session to start one")
        elif not studied_today:
            self._streak_desc.setText("Study today to keep it going")
        else:
            self._streak_desc.setText("Done for today. See you tomorrow!" if streak > 1 else "Nice start!")

    def _populate_goals(self, total_seconds: float, subjects: list[StudySubject], stats: dict[int, dict]) -> None:
        target_seconds = self._daily_goal_minutes(subjects) * 60
        pct = min(100, int(total_seconds / target_seconds * 100)) if target_seconds else 0
        self._goals_primary_progress.setValue(pct)
        self._goals_metric_lbl.setText(f"{_dur(total_seconds)} of {_dur(target_seconds)} · {pct}% achieved")

        # Per-subject targets, only for subjects that have one.
        self._clear_layout(self._goals_subject_quotas_layout)
        for subj in (s for s in subjects if s.daily_target_minutes > 0):
            act = float(stats.get(subj.id, {}).get("actual_work_s", 0.0))
            tgt = subj.daily_target_minutes * 60
            spct = min(100, int(act / tgt * 100))
            row = QHBoxLayout()
            name = QLabel(subj.name)
            name.setMinimumWidth(120)
            bar = QProgressBar()
            bar.setFixedHeight(6)
            bar.setTextVisible(False)
            bar.setValue(spct)
            bar.setAccessibleName(f"{subj.name} progress today")
            value = QLabel(f"{_dur(act)} / {_dur(tgt)}")
            value.setObjectName("student_hint")
            value.setMinimumWidth(90)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(name)
            row.addWidget(bar, 1)
            row.addWidget(value)
            self._goals_subject_quotas_layout.addLayout(row)

        # Today's plan: today's timetable blocks, then deadlines due soon.
        self._clear_layout(self._goals_checklist_layout)
        today = date.today()
        now = datetime.now()
        subject_names = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}
        blocks = sorted(
            (b for b in self._repo.get_study_blocks(on_date=today) if b.weekday == today.weekday()),
            key=lambda b: b.start_time,
        )
        horizon = datetime.combine(today + timedelta(days=3), datetime.max.time())
        tasks = sorted(
            (t for t in self._repo.get_study_planner_tasks() if not t.is_completed and t.due_at <= horizon),
            key=lambda t: t.due_at,
        )

        if not blocks and not tasks:
            empty = QLabel(
                "Nothing planned for today. Add a study block to your timetable, "
                "or a deadline so Notch can remind you."
            )
            empty.setObjectName("student_hint")
            empty.setWordWrap(True)
            self._goals_checklist_layout.addWidget(empty)
            return

        for b in blocks:
            row = QHBoxLayout()
            cb = QCheckBox()
            cb.setChecked(b.completed_for_date)
            cb.setAccessibleName(f"Mark {b.name or 'study block'} done")
            cb.clicked.connect(lambda chk, bid=b.id: self._toggle_block_completed(bid, chk))
            label = QLabel(
                f"{b.start_time}  {b.name or 'Study'}"
                + (f" · {subject_names[b.subject_id]}" if b.subject_id in subject_names else "")
                + f" · {_dur(b.work_minutes * b.intervals * 60)}"
            )
            if b.completed_for_date:
                label.setObjectName("student_hint")
            row.addWidget(cb)
            row.addWidget(label, 1)
            if not b.completed_for_date:
                start = QPushButton("Start")
                start.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                start.setEnabled(not self._controller.is_active)
                start.clicked.connect(lambda _c=False, bid=b.id: self._start_study_block(bid))
                row.addWidget(start)
            self._goals_checklist_layout.addLayout(row)

        for t in tasks:
            row = QHBoxLayout()
            cb = QCheckBox()
            cb.setAccessibleName(f"Mark {t.title} done")
            cb.clicked.connect(lambda chk, tid=t.id: self._set_planner_task_completed(tid, chk))
            if t.due_at < now:
                when = "overdue"
            elif t.due_at.date() == today:
                when = f"due {t.due_at.strftime('%H:%M')}"
            elif t.due_at.date() == today + timedelta(days=1):
                when = "due tomorrow"
            else:
                when = f"due {t.due_at.strftime('%a')}"
            label = QLabel(f"{t.task_type.title()}: {t.title} · {when}")
            if t.due_at < now:
                label.setObjectName("student_overdue")
            row.addWidget(cb)
            row.addWidget(label, 1)
            self._goals_checklist_layout.addLayout(row)

    # ------------------------------------------------------------------
    # Standard Helpers & Dialogs (Preserving 100% Backward Compatibility)
    # ------------------------------------------------------------------
    @staticmethod
    def _spinbox(minimum: int, maximum: int, value: int, suffix: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setSuffix(suffix)
        return spin

    @staticmethod
    def _subject_picker(subjects: list[StudySubject], selected_id: Optional[int] = None) -> QComboBox:
        combo = QComboBox()
        combo.addItem("No subject", None)
        for subject in subjects:
            combo.addItem(subject.name, subject.id)
        if selected_id is not None:
            index = combo.findData(selected_id)
            if index >= 0:
                combo.setCurrentIndex(index)
        return combo

    @staticmethod
    def _to_qdatetime(value: datetime) -> QDateTime:
        if value.tzinfo is not None:
            value = value.astimezone().replace(tzinfo=None)
        return QDateTime(
            QDate(value.year, value.month, value.day),
            QTime(value.hour, value.minute, value.second, value.microsecond // 1000),
        )

    def _connect_controller(self) -> None:
        self._controller.phase_changed.connect(self._update_active_session)
        self._controller.tick.connect(self._on_tick)
        self._controller.interval_changed.connect(self._on_interval_changed)
        self._controller.session_completed.connect(self._on_session_completed)
        self._controller.session_aborted.connect(self._on_session_aborted)

    def _add_subject(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Study Subject")
        form = QFormLayout(dialog)
        name_edit = QLineEdit()
        name_edit.setPlaceholderText("e.g. Mathematics")
        target = self._spinbox(0, 1440, 120, " min")
        weekly_target = self._spinbox(0, 10080, 600, " min")
        form.addRow("Subject name", name_edit)
        form.addRow("Daily study target", target)
        form.addRow("Weekly study target", weekly_target)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        subject = StudySubject(
            name=name_edit.text(),
            daily_target_minutes=target.value(),
            weekly_target_minutes=weekly_target.value(),
        )
        archived_match = self._repo.find_matching_archived_subject(subject.name)
        if archived_match is not None:
            ans = QMessageBox.question(
                self,
                "Archived Subject Found",
                f"'{archived_match.name}' is currently archived with its existing data.\n\nRestore it instead?",
                QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
                QMessageBox.StandardButton.Yes,
            )
            if ans == QMessageBox.StandardButton.Yes and archived_match.id is not None:
                self._repo.set_study_subject_active(int(archived_match.id), True)
                self.on_data_changed()
                self._subject_combo.setCurrentIndex(self._subject_combo.findData(archived_match.id))
            return
        try:
            self._repo.save_study_subject(subject)
        except DuplicateArchivedSubjectError as exc:
            ans = QMessageBox.question(
                self,
                "Archived Subject Found",
                f"'{exc.subject.name}' is currently archived with its existing data.\n\nRestore it instead?",
                QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
                QMessageBox.StandardButton.Yes,
            )
            if ans == QMessageBox.StandardButton.Yes and exc.subject.id is not None:
                self._repo.set_study_subject_active(int(exc.subject.id), True)
                self.on_data_changed()
                self._subject_combo.setCurrentIndex(self._subject_combo.findData(exc.subject.id))
            return
        except Exception as exc:
            QMessageBox.warning(self, "Subject not saved", str(exc))
            return
        self.on_data_changed()
        self._subject_combo.setCurrentIndex(self._subject_combo.findData(subject.id))

    def _start_session(self) -> None:
        if self._controller.is_active:
            self._active_status.setText("Finish or cancel the active session before starting another.")
            return

        study_mode = str(self._mode_combo.currentData())
        focus_mode = study_mode
        self._controller.focus_manager.set_mode(focus_mode)
        if not self._controller.focus_manager.ensure_mode_app_suggestions(focus_mode):
            self._open_focus_settings()
            self._active_status.setText(
                f"Add at least one allowed app for {self._mode_combo.currentText()} sessions, then start again."
            )
            return
        subject_id = self._subject_combo.currentData()
        subject_id = int(subject_id) if subject_id is not None else None
        goal = self._objective_edit.text().strip() or self._mode_combo.currentText()

        self._controller.transition_notifications = self._repo.get_setting("student_notify_transitions") != "0"
        started = self._controller.start_session(
            goal=goal,
            work_minutes=self._work_minutes.value(),
            break_minutes=self._break_minutes.value(),
            total_intervals=self._intervals.value(),
            preset=f"{self._work_minutes.value()}/{self._break_minutes.value()}",
            mode=focus_mode,
            strict_mode=self._repo.get_setting("student_strict_default") == "1",
            subject_id=subject_id,
            study_mode=study_mode,
        )
        if not started:
            self._active_status.setText("A session is already active or the selected subject is unavailable.")
            return
        self._last_session_message = ""
        self._update_active_session()
        self._update_form_enabled()

    def _toggle_pause(self) -> None:
        if self._controller.is_paused:
            self._controller.resume_session()
        else:
            self._controller.pause_session()
        self._update_active_session()

    def _finish_early(self) -> None:
        if self._controller.is_active:
            self._controller.finish_early()

    def _cancel_session(self) -> None:
        if not self._controller.is_active:
            return
        answer = QMessageBox.question(
            self, "Cancel study session?", "The time already focused will be kept in your study history.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._controller.cancel_session()

    def _on_tick(self, remaining: int, total: int) -> None:
        self._active_progress.setMaximum(max(1, total))
        self._active_progress.setValue(max(0, total - remaining))
        self._update_active_session()

    def _on_interval_changed(self, current: int, total: int) -> None:
        self._update_active_session()

    def _on_session_completed(self, session) -> None:
        mode_name = dict(STUDY_MODES).get(session.study_mode or "", "Study")
        result = {"completed": "completed", "finished_early": "finished early", "cancelled": "cancelled"}.get(
            session.status, session.status.replace("_", " ")
        )
        self._last_session_message = (
            f"Last {mode_name.lower()} session {result} · {_dur(session.actual_work_s)} focused."
        )
        if (
            self._pending_block_id is not None
            and self._pending_block_date is not None
            and session.status == "completed"
        ):
            self._repo.set_study_block_completed(
                self._pending_block_id,
                self._pending_block_date,
                True,
                session.id,
            )
        self._pending_block_id = None
        self._pending_block_date = None
        self.on_data_changed()

    def _on_session_aborted(self) -> None:
        self._pending_block_id = None
        self._pending_block_date = None
        self.on_data_changed()

    def _update_active_session(self, _phase: str = "") -> None:
        active = self._controller.is_active
        paused = self._controller.is_paused
        self._setup_box.setVisible(not active)
        self._active_frame.setVisible(active)
        if active:
            subject = self._repo.get_study_subject(self._controller.subject_id) if self._controller.subject_id else None
            parts = [self._controller.goal]
            if subject:
                parts.append(subject.name)
            self._active_title.setText(" · ".join(parts))
            remaining = max(0, int(self._controller.remaining_seconds))
            phase = "Break" if self._controller.phase.value.endswith("break") else "Focus"
            if paused:
                phase = "Paused"
            self._active_countdown.setText(f"{remaining // 60:02d}:{remaining % 60:02d}  {phase}")
            self._active_status.setText(
                f"Round {self._controller.current_interval} of {self._controller.total_intervals}"
                + (" · distractions are blocked" if phase == "Focus" else "")
            )
            self._pause_btn.setText("Resume" if paused else "Pause")
        else:
            self._active_status.setText(self._last_session_message or self._next_profile_hint())
            self._pause_btn.setText("Pause")
            self._active_progress.setValue(0)
        self._pause_btn.setEnabled(active)
        self._finish_btn.setEnabled(active)
        self._cancel_btn.setEnabled(active)
        self._update_form_enabled()

    def _update_form_enabled(self) -> None:
        enabled = not self._controller.is_active
        for widget in (
            self._mode_combo,
            self._subject_combo,
            self._add_subject_btn,
            self._objective_edit,
            self._work_minutes,
            self._break_minutes,
            self._intervals,
            self._start_btn,
            *self._preset_buttons,
            self._custom_timing_btn,
        ):
            widget.setEnabled(enabled)

    def _open_focus_settings(self) -> None:
        """Open the blocking rules for the session type currently selected."""
        mode = str(self._mode_combo.currentData())
        if mode in STUDENT_FOCUS_PROFILES:
            self.open_settings(profile=mode)
        else:
            # Deep Work / Reading use the general Focus profiles.
            self._controller.focus_manager.set_mode(mode)
            if self._navigate_to_focus:
                self._navigate_to_focus()

    def _next_profile_hint(self) -> str:
        return f"Uses the {self._mode_combo.currentText()} blocking rules."

    def _update_next_profile_hint(self, _index: int = -1) -> None:
        if not self._controller.is_active and not self._last_session_message:
            self._active_status.setText(self._next_profile_hint())

    def _add_study_block(self, block_id: Optional[int] = None) -> None:
        block = next(
            (item for item in self._repo.get_study_blocks(enabled_only=False) if item.id == block_id),
            None,
        ) if block_id is not None else None
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Study Block" if block else "Add Study Block")
        form = QFormLayout(dialog)
        name_edit = QLineEdit(block.name if block else "")
        name_edit.setPlaceholderText("e.g. Physics problem practice")
        weekday = QComboBox()
        for day_number, day_name in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")):
            weekday.addItem(day_name, day_number)
        weekday.setCurrentIndex(weekday.findData(block.weekday if block else date.today().weekday()))
        start_time = QTimeEdit()
        start_time.setDisplayFormat("HH:mm")
        start_time.setTime(QTime.fromString(block.start_time, "HH:mm") if block else QTime.currentTime())
        subject = self._subject_picker(self._repo.get_study_subjects(), block.subject_id if block else None)
        work = self._spinbox(1, 180, block.work_minutes if block else 25, " min / interval")
        breaks = self._spinbox(1, 30, block.break_minutes if block else 5, " min")
        intervals = self._spinbox(1, 8, block.intervals if block else 1, " intervals")
        form.addRow("Block name", name_edit)
        form.addRow("Repeat every", weekday)
        form.addRow("Start time", start_time)
        form.addRow("Subject", subject)
        form.addRow("Work interval", work)
        form.addRow("Break between intervals", breaks)
        form.addRow("Intervals", intervals)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        subject_id = subject.currentData()
        updated = StudyBlock(
            id=block.id if block else None,
            name=name_edit.text().strip() or (subject.currentText() if subject_id else "Study"),
            weekday=int(weekday.currentData()),
            start_time=start_time.time().toString("HH:mm"),
            work_minutes=work.value(),
            break_minutes=breaks.value(),
            intervals=intervals.value(),
            subject_id=int(subject_id) if subject_id is not None else None,
        )
        try:
            self._repo.save_study_block(updated)
        except Exception as exc:
            QMessageBox.warning(self, "Study block not saved", str(exc))
            return
        self.on_data_changed()

    def _add_planner_task(self, task_id: Optional[int] = None) -> None:
        task = next(
            (item for item in self._repo.get_study_planner_tasks() if item.id == task_id),
            None,
        ) if task_id is not None else None
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Study Task" if task else "Add Assignment, Exam or Revision")
        form = QFormLayout(dialog)
        title = QLineEdit(task.title if task else "")
        title.setPlaceholderText("e.g. Complete lab report")
        task_type = QComboBox()
        for key, label in (("assignment", "Assignment"), ("exam", "Exam"), ("revision", "Revision task")):
            task_type.addItem(label, key)
        if task:
            task_type.setCurrentIndex(task_type.findData(task.task_type))
        subject = self._subject_picker(self._repo.get_study_subjects(), task.subject_id if task else None)
        due_at = QDateTimeEdit()
        due_at.setCalendarPopup(True)
        due_at.setDisplayFormat("ddd, d MMM yyyy, HH:mm")
        due_at.setDateTime(self._to_qdatetime(task.due_at) if task else QDateTime.currentDateTime().addDays(1))
        reminder_enabled = QCheckBox("Remind me")
        reminder_enabled.setChecked(bool(task and task.reminder_at))
        reminder_at = QDateTimeEdit()
        reminder_at.setCalendarPopup(True)
        reminder_at.setDisplayFormat("ddd, d MMM yyyy, HH:mm")
        reminder_at.setDateTime(
            self._to_qdatetime(task.reminder_at)
            if task and task.reminder_at
            else due_at.dateTime().addSecs(-3600)
        )
        reminder_at.setEnabled(reminder_enabled.isChecked())
        reminder_enabled.toggled.connect(reminder_at.setEnabled)
        notes = QLineEdit(task.notes if task else "")
        notes.setPlaceholderText("Optional notes")
        form.addRow("Title", title)
        form.addRow("Type", task_type)
        form.addRow("Subject", subject)
        form.addRow("Due", due_at)
        form.addRow(reminder_enabled, reminder_at)
        form.addRow("Notes", notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        subject_id = subject.currentData()
        updated = StudyPlannerTask(
            id=task.id if task else None,
            title=title.text(),
            task_type=str(task_type.currentData()),
            due_at=due_at.dateTime().toPython(),
            subject_id=int(subject_id) if subject_id is not None else None,
            reminder_at=reminder_at.dateTime().toPython() if reminder_enabled.isChecked() else None,
            notes=notes.text(),
        )
        try:
            self._repo.save_study_planner_task(updated)
        except Exception as exc:
            QMessageBox.warning(self, "Study task not saved", str(exc))
            return
        self.on_data_changed()

    def _start_study_block(self, block_id: int) -> None:
        today = date.today()
        block = next(
            (item for item in self._repo.get_study_blocks(on_date=today) if item.id == block_id),
            None,
        )
        if block is None or block.weekday != today.weekday():
            return
        if block.completed_for_date:
            self._active_status.setText("This study block is already marked complete for today.")
            return
        if self._controller.is_active:
            self._active_status.setText("Finish or cancel the active session before starting another.")
            return

        self.switch_to_tab(self.TAB_TODAY)
        self._mode_combo.setCurrentIndex(self._mode_combo.findData("study"))
        self._subject_combo.setCurrentIndex(self._subject_combo.findData(block.subject_id) if block.subject_id else 0)
        self._work_minutes.setValue(block.work_minutes)
        self._break_minutes.setValue(block.break_minutes)
        self._intervals.setValue(block.intervals)
        self._objective_edit.setText(block.name or "Timetable study block")
        self._pending_block_id = block.id
        self._pending_block_date = today
        self._start_session()
        if not self._controller.is_active:
            self._pending_block_id = None
            self._pending_block_date = None

    def _toggle_block_completed(self, block_id: int, completed: bool) -> None:
        self._repo.set_study_block_completed(block_id, date.today(), completed)
        self.on_data_changed()

    def _delete_study_block(self, block_id: int) -> None:
        answer = QMessageBox.question(
            self, "Remove study block?", "This removes the recurring block from your timetable.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._repo.delete_study_block(block_id)
            self.on_data_changed()

    def _set_planner_task_completed(self, task_id: int, completed: bool) -> None:
        self._repo.set_study_planner_task_completed(task_id, completed)
        self.on_data_changed()

    def _delete_planner_task(self, task_id: int) -> None:
        answer = QMessageBox.question(
            self, "Remove study task?", "This removes the task and its reminder.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._repo.delete_study_planner_task(task_id)
            self.on_data_changed()

    def _check_due_reminders(self, now: Optional[datetime] = None) -> None:
        tasks = self._repo.claim_due_study_reminders(now)
        if not tasks:
            return
        if self._notifier is None:
            from notifications.notifier import Notifier
            self._notifier = Notifier()
        subjects = {item.id: item.name for item in self._repo.get_study_subjects(active_only=False)}
        for task in tasks:
            subject = subjects.get(task.subject_id)
            detail = f"{task.title} is due {task.due_at.strftime('%a, %d %b at %H:%M')}"
            if subject:
                detail += f" · {subject}"
            try:
                self._notifier.notify(f"{task.task_type.title()} reminder", detail, duration=7)
            except Exception:
                pass

    def _populate_timetable(self) -> None:
        self._clear_layout(self._timetable_layout)
        blocks = self._repo.get_study_blocks(on_date=date.today())
        if not blocks:
            empty = QLabel("Add recurring blocks to build a simple weekly study timetable.")
            empty.setObjectName("student_hint")
            self._timetable_layout.addWidget(empty)
            return

        subject_names = {
            subject.id: subject.name
            for subject in self._repo.get_study_subjects(active_only=False)
        }
        day_names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        for weekday, day_name in enumerate(day_names):
            day_blocks = [block for block in blocks if block.weekday == weekday]
            if not day_blocks:
                continue
            header = QLabel(f"{day_name}{' · Today' if weekday == date.today().weekday() else ''}")
            header.setObjectName("student_subject_name")
            self._timetable_layout.addWidget(header)
            for block in day_blocks:
                row = QHBoxLayout()
                work_s = block.work_minutes * block.intervals * 60
                break_s = block.break_minutes * max(0, block.intervals - 1) * 60
                break_text = (
                    f"{_dur(break_s)} break time"
                    if break_s else "no break"
                )
                subject_name = subject_names.get(block.subject_id, "No subject")
                detail = QLabel(
                    f"{block.start_time} · {block.name or 'Study'} · {subject_name} · "
                    f"{_dur(work_s)} work + {break_text}"
                )
                detail.setObjectName("student_session_row")
                detail.setWordWrap(True)
                row.addWidget(detail, 1)

                if weekday == date.today().weekday():
                    start = QPushButton("Start")
                    start.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                    start.setEnabled(not block.completed_for_date)
                    start.clicked.connect(lambda _checked=False, bid=block.id: self._start_study_block(bid))
                    row.addWidget(start)
                    done = QCheckBox("Done")
                    done.setChecked(block.completed_for_date)
                    done.clicked.connect(lambda checked, bid=block.id: self._toggle_block_completed(bid, checked))
                    row.addWidget(done)

                edit = QPushButton("Edit")
                edit.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                edit.clicked.connect(lambda _checked=False, bid=block.id: self._add_study_block(bid))
                row.addWidget(edit)
                remove = QPushButton("Remove")
                remove.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                remove.clicked.connect(lambda _checked=False, bid=block.id: self._delete_study_block(bid))
                row.addWidget(remove)
                self._timetable_layout.addLayout(row)

    def _populate_planner_tasks(self) -> None:
        self._clear_layout(self._planner_tasks_layout)
        recent_cutoff = datetime.combine(date.today() - timedelta(days=7), datetime.min.time())
        tasks = [
            task for task in self._repo.get_study_planner_tasks()
            if not task.is_completed or task.due_at >= recent_cutoff
        ][:12]
        if not tasks:
            empty = QLabel("Add an assignment, exam or revision task to track upcoming deadlines.")
            empty.setObjectName("student_hint")
            self._planner_tasks_layout.addWidget(empty)
            return

        subject_names = {
            subject.id: subject.name
            for subject in self._repo.get_study_subjects(active_only=False)
        }
        for task in tasks:
            row = QHBoxLayout()
            done = QCheckBox()
            done.setChecked(task.is_completed)
            done.setAccessibleName(f"Mark {task.title} complete")
            done.clicked.connect(
                lambda checked, tid=task.id: self._set_planner_task_completed(tid, checked)
            )
            row.addWidget(done)
            subject_name = subject_names.get(task.subject_id)
            due_label = task.due_at.strftime("%a, %d %b · %H:%M")
            if not task.is_completed and task.due_at < datetime.now():
                due_label = f"Overdue · {due_label}"
            text = QLabel(
                f"{task.task_type.title()} · {task.title} · {due_label}"
                + (f" · {subject_name}" if subject_name else "")
            )
            if task.task_type == "exam":
                topics = self._repo.get_study_exam_topics(task.id)
                revised = sum(topic.status == "revised" for topic in topics)
                text.setText(
                    f"{text.text()} · {self._exam_countdown(task.due_at)}"
                    f" · {revised}/{len(topics)} topics revised"
                )
            text.setObjectName("student_session_row")
            text.setWordWrap(True)
            row.addWidget(text, 1)
            if task.task_type == "exam":
                topics_button = QPushButton("Topics")
                topics_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                topics_button.setAccessibleName(f"Manage revision topics for {task.title}")
                topics_button.clicked.connect(
                    lambda _checked=False, tid=task.id: self._manage_exam_topics(tid)
                )
                row.addWidget(topics_button)
            edit = QPushButton("Edit")
            edit.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            edit.clicked.connect(lambda _checked=False, tid=task.id: self._add_planner_task(tid))
            row.addWidget(edit)
            remove = QPushButton("Remove")
            remove.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            remove.clicked.connect(lambda _checked=False, tid=task.id: self._delete_planner_task(tid))
            row.addWidget(remove)
            self._planner_tasks_layout.addLayout(row)

    @staticmethod
    def _exam_countdown(due_at: datetime, today: Optional[date] = None) -> str:
        days = (due_at.date() - (today or date.today())).days
        if days > 1:
            return f"Exam in {days} days"
        if days == 1:
            return "Exam tomorrow"
        if days == 0:
            return "Exam today"
        return f"Exam date passed by {abs(days)} {'day' if days == -1 else 'days'}"

    def _manage_exam_topics(self, exam_task_id: int) -> None:
        exam = next(
            (task for task in self._repo.get_study_planner_tasks() if task.id == exam_task_id),
            None,
        )
        if exam is None or exam.task_type != "exam":
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(f"Revision Topics — {exam.title}")
        dialog.setMinimumWidth(620)
        layout = QVBoxLayout(dialog)
        summary = QLabel()
        summary.setObjectName("student_hint")
        layout.addWidget(summary)
        topics_layout = QVBoxLayout()
        topics_layout.setSpacing(8)
        layout.addLayout(topics_layout)

        def save_topic(topic: StudyExamTopic, status: str, target_minutes: int) -> None:
            updated = StudyExamTopic(
                id=topic.id,
                exam_task_id=exam_task_id,
                title=topic.title,
                status=status,
                revision_target_minutes=target_minutes,
            )
            try:
                self._repo.save_study_exam_topic(updated)
            except Exception as exc:
                QMessageBox.warning(dialog, "Topic not saved", str(exc))
                return
            self._populate_planner_tasks()
            refresh_topics()

        def refresh_topics() -> None:
            self._clear_layout(topics_layout)
            topics = self._repo.get_study_exam_topics(exam_task_id)
            revised = sum(topic.status == "revised" for topic in topics)
            target_total = sum(topic.revision_target_minutes for topic in topics)
            summary.setText(
                f"{self._exam_countdown(exam.due_at)} · {revised} of {len(topics)} topics revised · "
                f"{_dur(target_total * 60)} revision target"
            )
            if not topics:
                empty = QLabel("Add chapters or topics to plan exam revision.")
                empty.setObjectName("student_hint")
                topics_layout.addWidget(empty)

            for topic in topics:
                row = QHBoxLayout()
                title_label = QLabel(topic.title)
                title_label.setObjectName("student_session_row")
                title_label.setWordWrap(True)
                row.addWidget(title_label, 1)

                status = QComboBox()
                for value, label in (
                    ("not_started", "Not started"),
                    ("in_progress", "In progress"),
                    ("revised", "Revised"),
                ):
                    status.addItem(label, value)
                status.setCurrentIndex(status.findData(topic.status))
                status.setAccessibleName(f"Revision status for {topic.title}")
                row.addWidget(status)

                target = self._spinbox(0, 600, topic.revision_target_minutes, " min target")
                target.setAccessibleName(f"Revision target for {topic.title}")
                row.addWidget(target)

                status.currentIndexChanged.connect(
                    lambda _index, item=topic, state=status, minutes=target: save_topic(
                        item, str(state.currentData()), minutes.value()
                    )
                )
                target.valueChanged.connect(
                    lambda minutes, item=topic, state=status: save_topic(
                        item, str(state.currentData()), minutes
                    )
                )

                remove = QPushButton("Remove")
                remove.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                remove.clicked.connect(
                    lambda _checked=False, topic_id=topic.id: self._delete_exam_topic(
                        dialog, topic_id, refresh_topics
                    )
                )
                row.addWidget(remove)
                topics_layout.addLayout(row)

        def add_topic() -> None:
            add_dialog = QDialog(dialog)
            add_dialog.setWindowTitle("Add Revision Topic")
            form = QFormLayout(add_dialog)
            title = QLineEdit()
            title.setPlaceholderText("e.g. Newton's laws")
            status = QComboBox()
            for value, label in (
                ("not_started", "Not started"),
                ("in_progress", "In progress"),
                ("revised", "Revised"),
            ):
                status.addItem(label, value)
            target = self._spinbox(0, 600, 30, " min target")
            form.addRow("Topic or chapter", title)
            form.addRow("Status", status)
            form.addRow("Revision target", target)
            buttons = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
            )
            buttons.accepted.connect(add_dialog.accept)
            buttons.rejected.connect(add_dialog.reject)
            form.addRow(buttons)
            if add_dialog.exec() != QDialog.DialogCode.Accepted:
                return
            try:
                self._repo.save_study_exam_topic(
                    StudyExamTopic(
                        exam_task_id=exam_task_id,
                        title=title.text(),
                        status=str(status.currentData()),
                        revision_target_minutes=target.value(),
                    )
                )
            except Exception as exc:
                QMessageBox.warning(dialog, "Topic not saved", str(exc))
                return
            self._populate_planner_tasks()
            refresh_topics()

        refresh_topics()
        add_button = QPushButton("Add topic or chapter")
        add_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_button.clicked.connect(add_topic)
        layout.addWidget(add_button)
        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_buttons.rejected.connect(dialog.reject)
        layout.addWidget(close_buttons)
        dialog.exec()

    def _delete_exam_topic(self, dialog: QDialog, topic_id: int, refresh) -> None:
        answer = QMessageBox.question(
            dialog,
            "Remove revision topic?",
            "This removes the topic from its exam plan.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._repo.delete_study_exam_topic(topic_id)
            self._populate_planner_tasks()
            refresh()

    def _populate_student_insights(self, today: date) -> None:
        week_start = today - timedelta(days=today.weekday())
        sessions = self._repo.get_student_study_sessions_for_range(week_start, today)
        actual_seconds = sum(session.actual_work_s for session in sessions)
        planned_seconds = sum(session.target_work_s for session in sessions)
        completed = sum(session.status == "completed" for session in sessions)
        completion_rate = (completed / len(sessions) * 100.0) if sessions else None
        rate_text = f"{completion_rate:.0f}% completed" if completion_rate is not None else "no sessions yet"
        session_noun = "session" if len(sessions) == 1 else "sessions"
        self._weekly_summary.setText(
            f"{_dur(actual_seconds)} focused · "
            f"{_dur(planned_seconds)} planned · "
            f"{completed} of {len(sessions)} {session_noun} completed ({rate_text})"
        )

        daily_seconds: dict[date, float] = {}
        for session in sessions:
            daily_seconds[session.started_at.date()] = (
                daily_seconds.get(session.started_at.date(), 0.0) + session.actual_work_s
            )
        self._clear_layout(self._weekly_trend_layout)
        trend_dates = [week_start + timedelta(days=offset) for offset in range(today.weekday() + 1)]
        trend_max = max((daily_seconds.get(day, 0.0) for day in trend_dates), default=0.0)
        for day in trend_dates:
            row = QHBoxLayout()
            label = QLabel(day.strftime("%a"))
            label.setMinimumWidth(34)
            bar = QProgressBar()
            bar.setRange(0, 100)
            seconds = daily_seconds.get(day, 0.0)
            bar.setValue(int(seconds / trend_max * 100) if trend_max else 0)
            bar.setTextVisible(False)
            bar.setMaximumHeight(8)
            bar.setAccessibleName(f"Study time on {day.strftime('%A')}")
            value = QLabel(_dur(seconds))
            value.setMinimumWidth(72)
            row.addWidget(label)
            row.addWidget(bar, 1)
            row.addWidget(value)
            self._weekly_trend_layout.addLayout(row)

        self._clear_layout(self._weekly_breakdown_layout)
        subject_stats = self._repo.get_study_subject_stats(week_start, today, active_only=False)
        subjects_with_time = [row for row in subject_stats if row["actual_work_s"] > 0]
        if subjects_with_time:
            subject_line = QLabel(
                "By subject: "
                + " · ".join(
                    f"{row['name']} {_dur(row['actual_work_s'])}"
                    for row in subjects_with_time[:5]
                )
            )
            subject_line.setObjectName("student_hint")
            subject_line.setWordWrap(True)
            self._weekly_breakdown_layout.addWidget(subject_line)

        distractions: dict[str, int] = {}
        for session in sessions:
            try:
                entries = json.loads(session.distractions_json or "[]")
            except (TypeError, ValueError):
                continue
            for entry in entries:
                process_name = str(entry.get("process_name", "")).strip()
                if process_name:
                    distractions[process_name] = distractions.get(process_name, 0) + int(entry.get("count", 0))
        if distractions:
            top = sorted(distractions.items(), key=lambda item: (-item[1], item[0].casefold()))[:3]
            distraction_line = QLabel(
                "Most blocked app attempts: "
                + " · ".join(f"{name} ({count})" for name, count in top)
            )
            distraction_line.setObjectName("student_hint")
            distraction_line.setWordWrap(True)
            self._weekly_breakdown_layout.addWidget(distraction_line)

    def _reload_subject_combo(self, subjects: list[StudySubject]) -> None:
        selected_id = self._subject_combo.currentData()
        self._subject_combo.blockSignals(True)
        self._subject_combo.clear()
        self._subject_combo.addItem("No subject", None)
        for subject in subjects:
            self._subject_combo.addItem(subject.name, subject.id)
        new_index = self._subject_combo.findData(selected_id) if selected_id is not None else 0
        self._subject_combo.setCurrentIndex(max(0, new_index))
        self._subject_combo.blockSignals(False)

        # Also reload history subject filter
        if hasattr(self, "_history_subject_combo"):
            h_sel = self._history_subject_combo.currentData()
            self._history_subject_combo.blockSignals(True)
            self._history_subject_combo.clear()
            self._history_subject_combo.addItem("All Subjects", None)
            for s in self._repo.get_study_subjects(active_only=False):
                self._history_subject_combo.addItem(s.name, s.id)
            h_idx = self._history_subject_combo.findData(h_sel)
            self._history_subject_combo.setCurrentIndex(max(0, h_idx))
            self._history_subject_combo.blockSignals(False)

    def _populate_recent_sessions(self, sessions, subjects: list[StudySubject]) -> None:
        self._clear_layout(self._recent_layout)
        names = {subject.id: subject.name for subject in self._repo.get_study_subjects(active_only=False)}
        if not sessions:
            empty = QLabel("Study sessions you start here will appear in this list.")
            empty.setObjectName("student_hint")
            self._recent_layout.addWidget(empty)
            return

        for session in sessions[:8]:
            subject_name = names.get(session.subject_id, "No subject")
            label = dict(STUDY_MODES).get(session.study_mode or "", "Study")
            row = QLabel(
                f"{session.goal} · {subject_name} · {label} · "
                f"{_dur(session.actual_work_s)} focused · "
                f"{session.status.replace('_', ' ')}"
            )
            row.setObjectName("student_session_row")
            row.setWordWrap(True)
            self._recent_layout.addWidget(row)

    def _archive_subject(self, subject_id: int) -> None:
        subj = self._repo.get_study_subject(subject_id)
        name = subj.name if subj else "this subject"
        ans = QMessageBox.question(
            self,
            "Archive Subject?",
            f"Archive '{name}'?\n\n"
            "All study sessions, workspace materials, questions, and history will remain preserved. "
            "You can restore it later from Student Space settings or Subjects.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._repo.set_study_subject_active(subject_id, False)
        self.on_data_changed()

    @staticmethod
    def _clear_layout(layout) -> None:
        # Hide and detach before deleteLater: deferred deletion only runs on a
        # later event-loop turn, and until then the old rows would still paint
        # underneath the freshly added ones.
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                StudentWorkspacePage._clear_layout(sub)
                sub.deleteLater()

    def _apply_theme(self, _is_dark: bool) -> None:
        tm = ThemeManager.instance()
        self.setStyleSheet(f"""
            QWidget#student_workspace_page,
            QWidget#student_workspace_content,
            QScrollArea#student_workspace_scroll {{
                background-color: {tm.color('bg')};
            }}
            QFrame#student_card {{
                background: {tm.color('surface_secondary')};
                border: 1px solid {tm.color('border')};
                border-radius: 16px;
            }}
            QFrame#student_active_frame, QFrame#student_subject_row {{
                background: {tm.color('surface')};
                border: 1px solid {tm.color('border')};
                border-radius: 10px;
            }}
            QLabel#section_title, QLabel#student_active_title {{
                color: {tm.color('text_main')}; font-size: 16px; font-weight: 700;
            }}
            QLabel#student_hint {{ color: {tm.color('text_sub')}; }}
            QLabel#student_today_summary {{
                color: {tm.color('accent')}; font-size: 14px; font-weight: 700;
                padding: 2px 0;
            }}
            QLabel#student_weekly_summary {{
                color: {tm.color('text_main')}; font-weight: 600; padding: 2px 0;
            }}
            QLabel#student_subject_name {{ color: {tm.color('text_main')}; font-weight: 700; }}
            QLabel#student_session_row {{
                color: {tm.color('text_sub')}; padding: 8px 2px;
                border-bottom: 1px solid {tm.color('border')};
            }}
            QPushButton#primary_action {{
                background: {tm.color('accent')}; color: #FFFFFF; border: none;
                border-radius: 8px; padding: 10px 16px; font-weight: 700;
            }}
            QPushButton#primary_action:hover {{ background: {tm.color('accent_hover')}; }}
            QPushButton#primary_action:focus {{
                border: 2px solid {tm.color('focus_ring')};
            }}
            QLabel#student_goal_metric {{
                color: {tm.color('text_main')}; font-size: 20px; font-weight: 700;
            }}
            QLabel#student_streak_number {{
                color: {tm.color('accent')}; font-size: 15px; font-weight: 700;
            }}
            QLabel#student_countdown {{
                color: {tm.color('text_main')}; font-size: 30px; font-weight: 700;
            }}
            QLabel#student_overdue {{ color: {tm.color('danger_text')}; font-weight: 600; }}
            QPushButton#student_chip {{
                background: {tm.color('surface')}; color: {tm.color('text_main')};
                border: 1px solid {tm.color('border')}; border-radius: 14px; padding: 6px 12px;
            }}
            QPushButton#student_chip:hover {{ border-color: {tm.color('accent')}; }}
            QPushButton#student_chip:checked {{
                background: {tm.color('accent')}; color: #FFFFFF; border-color: {tm.color('accent')};
            }}
            QPushButton#student_chip:disabled {{ color: {tm.color('text_sub')}; }}
            QPushButton#student_chip:focus {{ border: 2px solid {tm.color('focus_ring')}; }}
            QProgressBar {{
                background: {tm.color('border')}; border: none; border-radius: 4px;
            }}
            QProgressBar::chunk {{ background: {tm.color('accent')}; border-radius: 4px; }}
        """)


# Export alias so both StudentWorkspacePage and StudentSpacePage refer to this class
StudentSpacePage = StudentWorkspacePage

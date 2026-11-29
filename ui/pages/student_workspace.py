"""
EVAST Student Space 2.0 — Premium Digital Wellbeing & Academic Study Productivity Environment.

Features an 8-tab segmented command centre:
  0. Overview (Today's summary, streaks, weekly heatmap, upcoming deadlines, quick actions)
  1. Focus Mode (Pomodoro, 50m study, 90m deep work, custom intervals, live countdown cockpit)
  2. Distraction Blocker (OS-level process filtering via FocusManager & hosts-file DNS sinkholing)
  3. Study Planner (Academic subjects, weekly timetable recurring blocks, exam revision topics)
  4. Daily Goals (Daily target progress, subject quotas, today's checklist)
  5. Analytics (Calculated strictly from real database records, trends, distraction leaderboard)
  6. Focus History (Comprehensive filterable session history)
  7. Settings (Defaults, strict mode, auto-break, transition notifications, data management)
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
from ui.widgets.segmented_control import SegmentedControl
from utils.time_format import format_duration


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
    """EVAST Student Space 2.0 — Multi-tab standalone academic productivity command centre."""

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
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top Bar: Title & Navigation Segmented Control
        top_bar = QWidget()
        top_bar.setObjectName("student_top_bar")
        top_layout = QVBoxLayout(top_bar)
        top_layout.setContentsMargins(36, 24, 36, 14)
        top_layout.setSpacing(14)

        header = QVBoxLayout()
        header.setSpacing(4)
        title = QLabel("EVAST Student Space")
        title.setObjectName("page_title")
        subtitle = QLabel("Personal academic command centre for focus, distraction management, and study productivity.")
        subtitle.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(subtitle)
        top_layout.addLayout(header)

        # Segmented Control Tabs (8 Views)
        segments = [
            ("Overview", 0),
            ("Focus Mode", 1),
            ("Distraction Blocker", 2),
            ("Study Planner", 3),
            ("Daily Goals", 4),
            ("Analytics", 5),
            ("Focus History", 6),
            ("Settings", 7),
        ]
        self._seg_control = SegmentedControl(segments, default_index=0, parent=self)
        self._seg_control.index_changed.connect(self._on_tab_changed)
        top_layout.addWidget(self._seg_control)

        root.addWidget(top_bar)

        # Stacked Widget for the 8 Pages
        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, 1)

        # Build each tab view
        self._tab_0_overview = self._build_overview_tab()
        self._tab_1_focus = self._build_focus_tab()
        self._tab_2_blocker = self._build_blocker_tab()
        self._tab_3_planner = self._build_planner_tab()
        self._tab_4_goals = self._build_goals_tab()
        self._tab_5_analytics = self._build_analytics_tab()
        self._tab_6_history = self._build_history_tab()
        self._tab_7_settings = self._build_settings_tab()

        self._stack.addWidget(self._tab_0_overview)    # 0
        self._stack.addWidget(self._tab_1_focus)       # 1
        self._stack.addWidget(self._tab_2_blocker)     # 2
        self._stack.addWidget(self._tab_3_planner)     # 3
        self._stack.addWidget(self._tab_4_goals)       # 4
        self._stack.addWidget(self._tab_5_analytics)   # 5
        self._stack.addWidget(self._tab_6_history)     # 6
        self._stack.addWidget(self._tab_7_settings)    # 7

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

    def _on_tab_changed(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self.on_data_changed()

    def switch_to_tab(self, index: int) -> None:
        self._seg_control.set_current_index(index)

    # ------------------------------------------------------------------
    # TAB 0: OVERVIEW
    # ------------------------------------------------------------------
    def _build_overview_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Today summary badge
        self._today_summary = QLabel()
        self._today_summary.setObjectName("student_today_summary")
        layout.addWidget(self._today_summary)

        # Quick action row
        quick_row = QHBoxLayout()
        quick_start_btn = QPushButton("▶  Start Focus Session")
        quick_start_btn.setObjectName("primary_action")
        quick_start_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        quick_start_btn.clicked.connect(lambda: self.switch_to_tab(1))
        quick_plan_btn = QPushButton("+ Plan Deadline")
        quick_plan_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        quick_plan_btn.clicked.connect(lambda: self._add_planner_task())
        quick_row.addWidget(quick_start_btn)
        quick_row.addWidget(quick_plan_btn)
        if self._navigate_to_study_workspace is not None:
            open_sw_btn = QPushButton("📚 Study Workspace")
            open_sw_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            open_sw_btn.clicked.connect(self._navigate_to_study_workspace)
            quick_row.addWidget(open_sw_btn)
        quick_row.addStretch()
        layout.addLayout(quick_row)

        # Streak Card
        streak_card = QFrame()
        streak_card.setObjectName("student_card")
        sc_layout = QHBoxLayout(streak_card)
        sc_layout.setContentsMargins(20, 16, 20, 16)
        self._streak_number = QLabel("—")
        self._streak_number.setObjectName("metric_large")
        streak_info = QVBoxLayout()
        streak_title = QLabel("Study Streak")
        streak_title.setObjectName("section_title")
        self._streak_desc = QLabel("Complete at least one session daily to build your consistency streak.")
        self._streak_desc.setObjectName("student_hint")
        streak_info.addWidget(streak_title)
        streak_info.addWidget(self._streak_desc)
        sc_layout.addWidget(self._streak_number)
        sc_layout.addSpacing(16)
        sc_layout.addLayout(streak_info, 1)
        layout.addWidget(streak_card)

        # Insights Section
        insights_card = QFrame()
        insights_card.setObjectName("student_card")
        ic_layout = QVBoxLayout(insights_card)
        ic_layout.setContentsMargins(20, 18, 20, 20)
        ic_layout.setSpacing(10)
        heading = QLabel("This week")
        heading.setObjectName("section_title")
        self._weekly_summary = QLabel()
        self._weekly_summary.setObjectName("student_weekly_summary")
        self._weekly_summary.setWordWrap(True)
        ic_layout.addWidget(heading)
        ic_layout.addWidget(self._weekly_summary)
        self._weekly_trend_layout = QVBoxLayout()
        self._weekly_trend_layout.setSpacing(5)
        ic_layout.addLayout(self._weekly_trend_layout)
        self._weekly_breakdown_layout = QVBoxLayout()
        self._weekly_breakdown_layout.setSpacing(4)
        ic_layout.addLayout(self._weekly_breakdown_layout)
        layout.addWidget(insights_card)

        # Today's study sessions
        recent_card = QFrame()
        recent_card.setObjectName("student_card")
        rc_layout = QVBoxLayout(recent_card)
        rc_layout.setContentsMargins(20, 18, 20, 20)
        rc_layout.setSpacing(12)
        rc_heading = QLabel("Today's study sessions")
        rc_heading.setObjectName("section_title")
        rc_layout.addWidget(rc_heading)
        self._recent_layout = QVBoxLayout()
        self._recent_layout.setSpacing(8)
        rc_layout.addLayout(self._recent_layout)
        layout.addWidget(recent_card)

        layout.addStretch()
        return scroll

    # ------------------------------------------------------------------
    # TAB 1: FOCUS MODE
    # ------------------------------------------------------------------
    def _build_focus_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Session configuration card
        card = QFrame()
        card.setObjectName("student_card")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(24, 20, 24, 22)
        c_layout.setSpacing(14)

        heading_row = QHBoxLayout()
        heading = QLabel("Start a study session")
        heading.setObjectName("section_title")
        heading_row.addWidget(heading)
        heading_row.addStretch()
        self._focus_settings_btn = QPushButton("Configure selected mode")
        self._focus_settings_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._focus_settings_btn.clicked.connect(self._open_focus_settings)
        heading_row.addWidget(self._focus_settings_btn)
        c_layout.addLayout(heading_row)

        hint = QLabel("Each session type keeps its own allowed apps and blocked websites.")
        hint.setObjectName("student_hint")
        c_layout.addWidget(hint)

        form = QGridLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self._mode_combo = QComboBox()
        for key, label in STUDY_MODES:
            self._mode_combo.addItem(label, key)
        self._mode_combo.currentIndexChanged.connect(self._update_next_profile_hint)
        form.addWidget(QLabel("Session type"), 0, 0)
        form.addWidget(self._mode_combo, 0, 1)

        subject_row = QHBoxLayout()
        self._subject_combo = QComboBox()
        self._subject_combo.setMinimumWidth(180)
        self._add_subject_btn = QPushButton("Add subject")
        self._add_subject_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._add_subject_btn.clicked.connect(self._add_subject)
        subject_row.addWidget(self._subject_combo, 1)
        subject_row.addWidget(self._add_subject_btn)
        form.addWidget(QLabel("Subject"), 0, 2)
        form.addLayout(subject_row, 0, 3)

        self._objective_edit = QLineEdit()
        self._objective_edit.setPlaceholderText("Optional objective, e.g. revise vectors chapter")
        form.addWidget(QLabel("Objective"), 1, 0)
        form.addWidget(self._objective_edit, 1, 1, 1, 3)

        self._work_minutes = self._spinbox(1, 180, 25, " min")
        self._break_minutes = self._spinbox(1, 30, 5, " min")
        self._intervals = self._spinbox(1, 8, 1, " intervals")
        form.addWidget(QLabel("Work interval"), 2, 0)
        form.addWidget(self._work_minutes, 2, 1)
        form.addWidget(QLabel("Break between intervals"), 2, 2)
        form.addWidget(self._break_minutes, 2, 3)
        form.addWidget(QLabel("Intervals"), 3, 0)
        form.addWidget(self._intervals, 3, 1)
        c_layout.addLayout(form)

        # Quick preset buttons
        presets = QHBoxLayout()
        presets.addWidget(QLabel("Quick presets:"))
        preset_values = [("15 min", 15, 3, 1), ("25/5 Pomodoro", 25, 5, 4), ("50 min Study", 50, 10, 2), ("90 min Deep Work", 90, 15, 1)]
        for label, wm, bm, iv in preset_values:
            button = QPushButton(label)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.clicked.connect(lambda _c=False, w=wm, b=bm, i=iv: self._apply_focus_preset(w, b, i))
            presets.addWidget(button)
        presets.addStretch()
        c_layout.addLayout(presets)

        self._start_btn = QPushButton("Start Study Session")
        self._start_btn.setObjectName("primary_action")
        self._start_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._start_btn.clicked.connect(self._start_session)
        c_layout.addWidget(self._start_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        # Active Session Cockpit
        self._active_frame = QFrame()
        self._active_frame.setObjectName("student_active_frame")
        active_layout = QVBoxLayout(self._active_frame)
        active_layout.setContentsMargins(18, 14, 18, 14)
        active_layout.setSpacing(10)
        self._active_title = QLabel("No study session active")
        self._active_title.setObjectName("student_active_title")
        self._active_status = QLabel("Your next session will use its matching focus profile.")
        self._active_status.setObjectName("student_hint")
        self._active_progress = QProgressBar()
        self._active_progress.setTextVisible(False)
        self._active_progress.setFixedHeight(8)

        active_layout.addWidget(self._active_title)
        active_layout.addWidget(self._active_status)
        active_layout.addWidget(self._active_progress)

        active_buttons = QHBoxLayout()
        self._pause_btn = QPushButton("Pause")
        self._pause_btn.clicked.connect(self._toggle_pause)
        self._finish_btn = QPushButton("Finish early")
        self._finish_btn.clicked.connect(self._finish_early)
        self._cancel_btn = QPushButton("Cancel session")
        self._cancel_btn.clicked.connect(self._cancel_session)
        for button in (self._pause_btn, self._finish_btn, self._cancel_btn):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            active_buttons.addWidget(button)
        active_buttons.addStretch()
        active_layout.addLayout(active_buttons)

        c_layout.addWidget(self._active_frame)
        layout.addWidget(card)

        layout.addStretch()
        return scroll

    def _apply_focus_preset(self, work: int, brk: int, intervals: int) -> None:
        self._work_minutes.setValue(work)
        self._break_minutes.setValue(brk)
        self._intervals.setValue(intervals)

    # ------------------------------------------------------------------
    # TAB 2: DISTRACTION BLOCKER
    # ------------------------------------------------------------------
    def _build_blocker_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Status Banner
        status_card = QFrame()
        status_card.setObjectName("student_card")
        sc_layout = QHBoxLayout(status_card)
        sc_layout.setContentsMargins(20, 16, 20, 16)
        self._blocker_status_badge = QLabel("STANDBY")
        self._blocker_status_badge.setObjectName("student_active_title")
        self._blocker_status_text = QLabel("Distraction blocking activates automatically during active Focus Mode sessions.")
        self._blocker_status_text.setObjectName("student_hint")
        sc_layout.addWidget(self._blocker_status_badge)
        sc_layout.addSpacing(12)
        sc_layout.addWidget(self._blocker_status_text, 1)
        layout.addWidget(status_card)

        # Profile Selector
        prof_card = QFrame()
        prof_card.setObjectName("student_card")
        pc_layout = QHBoxLayout(prof_card)
        pc_layout.setContentsMargins(20, 14, 20, 14)
        pc_layout.addWidget(QLabel("Configure Focus Profile:"))
        self._blocker_profile_combo = QComboBox()
        self._blocker_profile_combo.setMinimumWidth(200)
        for key, name in STUDENT_FOCUS_PROFILES.items():
            self._blocker_profile_combo.addItem(f"{name} ({key})", key)
        self._blocker_profile_combo.currentIndexChanged.connect(self._on_blocker_profile_changed)
        pc_layout.addWidget(self._blocker_profile_combo)
        pc_layout.addStretch()
        layout.addWidget(prof_card)

        # Allowed Apps for Selected Profile
        apps_card = QFrame()
        apps_card.setObjectName("student_card")
        ac_layout = QVBoxLayout(apps_card)
        ac_layout.setContentsMargins(20, 18, 20, 20)
        ac_layout.setSpacing(12)

        app_title_row = QHBoxLayout()
        app_heading = QLabel("Allowed Applications for this Profile")
        app_heading.setObjectName("section_title")
        app_title_row.addWidget(app_heading)
        app_title_row.addStretch()

        add_app_btn = QPushButton("+ Add Application")
        add_app_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_app_btn.clicked.connect(self._add_allowed_app)
        app_title_row.addWidget(add_app_btn)

        auto_detect_btn = QPushButton("Auto-Detect Productivity Apps")
        auto_detect_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        auto_detect_btn.clicked.connect(self._auto_detect_apps)
        app_title_row.addWidget(auto_detect_btn)
        ac_layout.addLayout(app_title_row)

        app_hint = QLabel("Study profiles use an ALLOWLIST model: only apps listed below can remain active. All other user-facing apps will be minimized.")
        app_hint.setObjectName("student_hint")
        ac_layout.addWidget(app_hint)

        self._blocker_apps_layout = QVBoxLayout()
        self._blocker_apps_layout.setSpacing(6)
        ac_layout.addLayout(self._blocker_apps_layout)
        layout.addWidget(apps_card)

        # Blocked Websites for Selected Profile
        web_card = QFrame()
        web_card.setObjectName("student_card")
        wc_layout = QVBoxLayout(web_card)
        wc_layout.setContentsMargins(20, 18, 20, 20)
        wc_layout.setSpacing(12)

        web_title_row = QHBoxLayout()
        web_heading = QLabel("Blocked Websites & Domains")
        web_heading.setObjectName("section_title")
        web_title_row.addWidget(web_heading)
        web_title_row.addStretch()

        add_web_btn = QPushButton("+ Add Domain")
        add_web_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_web_btn.clicked.connect(self._add_blocked_website)
        web_title_row.addWidget(add_web_btn)
        wc_layout.addLayout(web_title_row)

        web_hint = QLabel("Websites listed below are redirected to localhost via Windows hosts file sinkholing during active sessions.")
        web_hint.setObjectName("student_hint")
        wc_layout.addWidget(web_hint)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Add preset pack:"))
        for pname, pdomains in WEBSITE_PRESETS.items():
            pbtn = QPushButton(f"+ {pname}")
            pbtn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            pbtn.clicked.connect(lambda _c=False, doms=pdomains: self._add_preset_websites(doms))
            preset_row.addWidget(pbtn)
        preset_row.addStretch()
        wc_layout.addLayout(preset_row)

        self._blocker_web_layout = QVBoxLayout()
        self._blocker_web_layout.setSpacing(6)
        wc_layout.addLayout(self._blocker_web_layout)
        layout.addWidget(web_card)

        layout.addStretch()
        return scroll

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
            empty = QLabel("No allowed apps specified yet. Click 'Auto-Detect' or '+ Add Application'.")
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
        QMessageBox.information(self, "Auto-Detect", f"Added {added} detected productivity applications to '{mode}'.")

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

    # ------------------------------------------------------------------
    # TAB 3: STUDY PLANNER
    # ------------------------------------------------------------------
    def _build_planner_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Subjects
        self._build_subject_section()
        layout.addWidget(self._subjects_card)

        # Weekly timetable
        tt_card = QFrame()
        tt_card.setObjectName("student_card")
        tt_layout = QVBoxLayout(tt_card)
        tt_layout.setContentsMargins(20, 18, 20, 20)
        tt_layout.setSpacing(12)
        tt_heading_row = QHBoxLayout()
        tt_heading = QLabel("Weekly timetable")
        tt_heading.setObjectName("section_title")
        tt_heading_row.addWidget(tt_heading)
        tt_heading_row.addStretch()
        add_tt_btn = QPushButton("Add study block")
        add_tt_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_tt_btn.clicked.connect(self._add_study_block)
        tt_heading_row.addWidget(add_tt_btn)
        tt_layout.addLayout(tt_heading_row)
        self._timetable_layout = QVBoxLayout()
        self._timetable_layout.setSpacing(7)
        tt_layout.addLayout(self._timetable_layout)
        layout.addWidget(tt_card)

        # Deadlines
        dl_card = QFrame()
        dl_card.setObjectName("student_card")
        dl_layout = QVBoxLayout(dl_card)
        dl_layout.setContentsMargins(20, 18, 20, 20)
        dl_layout.setSpacing(12)
        dl_heading_row = QHBoxLayout()
        dl_heading = QLabel("Assignments, exams and revision")
        dl_heading.setObjectName("section_title")
        dl_heading_row.addWidget(dl_heading)
        dl_heading_row.addStretch()
        add_dl_btn = QPushButton("Add deadline")
        add_dl_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_dl_btn.clicked.connect(self._add_planner_task)
        dl_heading_row.addWidget(add_dl_btn)
        dl_layout.addLayout(dl_heading_row)
        self._planner_tasks_layout = QVBoxLayout()
        self._planner_tasks_layout.setSpacing(7)
        dl_layout.addLayout(self._planner_tasks_layout)
        layout.addWidget(dl_card)

        layout.addStretch()
        return scroll

    def _build_subject_section(self) -> None:
        self._subjects_card = QFrame()
        self._subjects_card.setObjectName("student_card")
        layout = QVBoxLayout(self._subjects_card)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(12)
        heading_row = QHBoxLayout()
        heading = QLabel("Subjects")
        heading.setObjectName("section_title")
        heading_row.addWidget(heading)
        heading_row.addStretch()
        add_btn = QPushButton("+ Add subject")
        add_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_btn.clicked.connect(self._add_subject)
        heading_row.addWidget(add_btn)
        layout.addLayout(heading_row)
        self._subjects_layout = QVBoxLayout()
        self._subjects_layout.setSpacing(8)
        layout.addLayout(self._subjects_layout)

    # ------------------------------------------------------------------
    # TAB 4: DAILY GOALS
    # ------------------------------------------------------------------
    def _build_goals_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Target card
        t_card = QFrame()
        t_card.setObjectName("student_card")
        tc_layout = QVBoxLayout(t_card)
        tc_layout.setContentsMargins(20, 18, 20, 20)
        tc_layout.setSpacing(12)

        t_row = QHBoxLayout()
        t_heading = QLabel("Today's Study Quota Progress")
        t_heading.setObjectName("section_title")
        t_row.addWidget(t_heading)
        t_row.addStretch()
        set_quota_btn = QPushButton("Set Target")
        set_quota_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        set_quota_btn.clicked.connect(self._set_daily_goal)
        t_row.addWidget(set_quota_btn)
        tc_layout.addLayout(t_row)

        self._goals_primary_progress = QProgressBar()
        self._goals_primary_progress.setFixedHeight(12)
        self._goals_primary_progress.setTextVisible(False)
        tc_layout.addWidget(self._goals_primary_progress)

        self._goals_metric_lbl = QLabel("")
        self._goals_metric_lbl.setObjectName("student_today_summary")
        tc_layout.addWidget(self._goals_metric_lbl)
        layout.addWidget(t_card)

        # Subject quotas
        sq_card = QFrame()
        sq_card.setObjectName("student_card")
        sq_layout = QVBoxLayout(sq_card)
        sq_layout.setContentsMargins(20, 18, 20, 20)
        sq_layout.setSpacing(10)
        sq_heading = QLabel("Subject Daily Quotas")
        sq_heading.setObjectName("section_title")
        sq_layout.addWidget(sq_heading)
        self._goals_subject_quotas_layout = QVBoxLayout()
        self._goals_subject_quotas_layout.setSpacing(8)
        sq_layout.addLayout(self._goals_subject_quotas_layout)
        layout.addWidget(sq_card)

        # Today's checklist
        cl_card = QFrame()
        cl_card.setObjectName("student_card")
        cl_layout = QVBoxLayout(cl_card)
        cl_layout.setContentsMargins(20, 18, 20, 20)
        cl_layout.setSpacing(10)
        cl_heading = QLabel("Today's Checklist")
        cl_heading.setObjectName("section_title")
        cl_layout.addWidget(cl_heading)
        self._goals_checklist_layout = QVBoxLayout()
        self._goals_checklist_layout.setSpacing(6)
        cl_layout.addLayout(self._goals_checklist_layout)
        layout.addWidget(cl_card)

        layout.addStretch()
        return scroll

    def _set_daily_goal(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Set Daily Study Target")
        form = QFormLayout(dialog)
        spin = QSpinBox()
        spin.setRange(15, 1440)
        stored = self._repo.get_setting("student_daily_target_minutes")
        spin.setValue(int(stored) if stored else 120)
        spin.setSuffix(" min")
        form.addRow("Daily Target:", spin)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._repo.set_setting("student_daily_target_minutes", str(spin.value()))
            self.on_data_changed()

    # ------------------------------------------------------------------
    # TAB 5: ANALYTICS
    # ------------------------------------------------------------------
    def _build_analytics_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Range filter
        rf_card = QFrame()
        rf_card.setObjectName("student_card")
        rfc_layout = QHBoxLayout(rf_card)
        rfc_layout.setContentsMargins(20, 14, 20, 14)
        rfc_layout.addWidget(QLabel("Analytics Time Period:"))
        self._analytics_range_combo = QComboBox()
        self._analytics_range_combo.addItem("Last 7 Days", 7)
        self._analytics_range_combo.addItem("Last 14 Days", 14)
        self._analytics_range_combo.addItem("Last 30 Days", 30)
        self._analytics_range_combo.addItem("Last 90 Days", 90)
        self._analytics_range_combo.currentIndexChanged.connect(lambda _: self._populate_analytics())
        rfc_layout.addWidget(self._analytics_range_combo)
        rfc_layout.addStretch()
        layout.addWidget(rf_card)

        # KPI Summary
        kpi_card = QFrame()
        kpi_card.setObjectName("student_card")
        kc_layout = QVBoxLayout(kpi_card)
        kc_layout.setContentsMargins(20, 18, 20, 20)
        kc_layout.setSpacing(12)
        kc_heading = QLabel("Summary KPIs")
        kc_heading.setObjectName("section_title")
        kc_layout.addWidget(kc_heading)
        self._analytics_kpi_grid = QGridLayout()
        self._analytics_kpi_grid.setSpacing(14)
        kc_layout.addLayout(self._analytics_kpi_grid)
        layout.addWidget(kpi_card)

        # Daily trends
        tr_card = QFrame()
        tr_card.setObjectName("student_card")
        tc_layout = QVBoxLayout(tr_card)
        tc_layout.setContentsMargins(20, 18, 20, 20)
        tc_layout.setSpacing(10)
        tc_heading = QLabel("Daily Focus Activity")
        tc_heading.setObjectName("section_title")
        tc_layout.addWidget(tc_heading)
        self._analytics_trend_layout = QVBoxLayout()
        self._analytics_trend_layout.setSpacing(6)
        tc_layout.addLayout(self._analytics_trend_layout)
        layout.addWidget(tr_card)

        # Subject breakdown
        sb_card = QFrame()
        sb_card.setObjectName("student_card")
        sbc_layout = QVBoxLayout(sb_card)
        sbc_layout.setContentsMargins(20, 18, 20, 20)
        sbc_layout.setSpacing(10)
        sbc_heading = QLabel("Time by Subject")
        sbc_heading.setObjectName("section_title")
        sbc_layout.addWidget(sbc_heading)
        self._analytics_subject_layout = QVBoxLayout()
        self._analytics_subject_layout.setSpacing(8)
        sbc_layout.addLayout(self._analytics_subject_layout)
        layout.addWidget(sb_card)

        # Distraction analysis
        da_card = QFrame()
        da_card.setObjectName("student_card")
        dac_layout = QVBoxLayout(da_card)
        dac_layout.setContentsMargins(20, 18, 20, 20)
        dac_layout.setSpacing(10)
        dac_heading = QLabel("Distraction Attempts Blocked")
        dac_heading.setObjectName("section_title")
        dac_layout.addWidget(dac_heading)
        self._analytics_distraction_layout = QVBoxLayout()
        self._analytics_distraction_layout.setSpacing(6)
        dac_layout.addLayout(self._analytics_distraction_layout)
        layout.addWidget(da_card)

        layout.addStretch()
        return scroll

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
            (format_duration(total_work, compact=True), "total focus"),
            (str(len(sessions)), "sessions"),
            (rate, "completion rate"),
            (format_duration(avg, compact=True), "avg length"),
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

            t_lbl = QLabel(format_duration(s_val, compact=True))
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
                top.addWidget(QLabel(f"{format_duration(r['actual_work_s'], compact=True)} ({pct}%)"))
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

    # ------------------------------------------------------------------
    # TAB 6: FOCUS HISTORY
    # ------------------------------------------------------------------
    def _build_history_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Filter bar
        fb_card = QFrame()
        fb_card.setObjectName("student_card")
        fbc_layout = QHBoxLayout(fb_card)
        fbc_layout.setContentsMargins(20, 14, 20, 14)

        fbc_layout.addWidget(QLabel("Subject:"))
        self._history_subject_combo = QComboBox()
        self._history_subject_combo.addItem("All Subjects", None)
        self._history_subject_combo.currentIndexChanged.connect(lambda _: self._populate_history())
        fbc_layout.addWidget(self._history_subject_combo)

        fbc_layout.addWidget(QLabel("Mode:"))
        self._history_mode_combo = QComboBox()
        self._history_mode_combo.addItem("All Modes", None)
        for k, v in STUDY_MODES:
            self._history_mode_combo.addItem(v, k)
        self._history_mode_combo.currentIndexChanged.connect(lambda _: self._populate_history())
        fbc_layout.addWidget(self._history_mode_combo)

        fbc_layout.addWidget(QLabel("Status:"))
        self._history_status_combo = QComboBox()
        self._history_status_combo.addItem("All Statuses", None)
        self._history_status_combo.addItem("Completed", "completed")
        self._history_status_combo.addItem("Finished Early", "finished_early")
        self._history_status_combo.addItem("Cancelled", "cancelled")
        self._history_status_combo.currentIndexChanged.connect(lambda _: self._populate_history())
        fbc_layout.addWidget(self._history_status_combo)

        fbc_layout.addStretch()
        layout.addWidget(fb_card)

        # List card
        h_card = QFrame()
        h_card.setObjectName("student_card")
        hc_layout = QVBoxLayout(h_card)
        hc_layout.setContentsMargins(20, 18, 20, 20)
        hc_layout.setSpacing(10)
        self._history_summary_lbl = QLabel()
        self._history_summary_lbl.setObjectName("student_hint")
        hc_layout.addWidget(self._history_summary_lbl)
        self._history_sessions_layout = QVBoxLayout()
        self._history_sessions_layout.setSpacing(8)
        hc_layout.addLayout(self._history_sessions_layout)
        layout.addWidget(h_card)

        layout.addStretch()
        return scroll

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
            f"Showing {len(filtered)} session(s) · {format_duration(tot_s, compact=True)} total focused"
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
                f"Focused: {format_duration(sess.actual_work_s, compact=True)} / {format_duration(sess.target_work_s, compact=True)}  •  "
                f"Intervals: {sess.intervals_completed}/{sess.total_intervals}  •  "
                f"Mode: {sess.study_mode or 'study'}"
            )
            details.setObjectName("student_hint")
            fl.addWidget(details)

            self._history_sessions_layout.addWidget(frame)

    # ------------------------------------------------------------------
    # TAB 7: SETTINGS
    # ------------------------------------------------------------------
    def _build_settings_tab(self) -> QWidget:
        scroll, layout = self._create_scroll_wrapper()

        # Defaults
        d_card = QFrame()
        d_card.setObjectName("student_card")
        dc_layout = QVBoxLayout(d_card)
        dc_layout.setContentsMargins(20, 18, 20, 20)
        dc_layout.setSpacing(12)
        d_heading = QLabel("Default Session Settings")
        d_heading.setObjectName("section_title")
        dc_layout.addWidget(d_heading)

        form = QFormLayout()
        form.setSpacing(10)
        self._settings_mode_combo = QComboBox()
        for k, v in STUDY_MODES:
            self._settings_mode_combo.addItem(v, k)
        self._settings_mode_combo.currentIndexChanged.connect(
            lambda _: self._repo.set_setting("student_default_mode", str(self._settings_mode_combo.currentData()))
        )
        form.addRow("Default Mode:", self._settings_mode_combo)

        self._settings_work_spin = self._spinbox(5, 180, 25, " min")
        self._settings_work_spin.valueChanged.connect(
            lambda val: self._repo.set_setting("student_default_work_min", str(val))
        )
        form.addRow("Default Work Interval:", self._settings_work_spin)

        self._settings_break_spin = self._spinbox(1, 60, 5, " min")
        self._settings_break_spin.valueChanged.connect(
            lambda val: self._repo.set_setting("student_default_break_min", str(val))
        )
        form.addRow("Default Break Interval:", self._settings_break_spin)
        dc_layout.addLayout(form)
        layout.addWidget(d_card)

        # Behavior
        b_card = QFrame()
        b_card.setObjectName("student_card")
        bc_layout = QVBoxLayout(b_card)
        bc_layout.setContentsMargins(20, 18, 20, 20)
        bc_layout.setSpacing(10)
        b_heading = QLabel("Focus Enforcement Behavior")
        b_heading.setObjectName("section_title")
        bc_layout.addWidget(b_heading)

        self._settings_strict_cb = QCheckBox("Enable Strict Focus Mode by default")
        self._settings_strict_cb.toggled.connect(
            lambda chk: self._repo.set_setting("student_strict_default", "1" if chk else "0")
        )
        bc_layout.addWidget(self._settings_strict_cb)

        self._settings_autobreak_cb = QCheckBox("Automatically start break interval when work finishes")
        self._settings_autobreak_cb.toggled.connect(
            lambda chk: self._repo.set_setting("student_auto_break", "1" if chk else "0")
        )
        bc_layout.addWidget(self._settings_autobreak_cb)

        self._settings_notify_cb = QCheckBox("Show Windows toast notification upon interval transitions")
        self._settings_notify_cb.toggled.connect(
            lambda chk: self._repo.set_setting("student_notify_transitions", "1" if chk else "0")
        )
        bc_layout.addWidget(self._settings_notify_cb)
        layout.addWidget(b_card)

        # Selective archive management
        res_card = QFrame()
        res_card.setObjectName("student_card")
        rc_layout = QVBoxLayout(res_card)
        rc_layout.setContentsMargins(20, 18, 20, 20)
        rc_layout.setSpacing(10)
        rc_heading = QLabel("Academic Data Management")
        rc_heading.setObjectName("section_title")
        rc_layout.addWidget(rc_heading)
        rc_hint = QLabel("Restore individual archived subjects without affecting other archived subjects.")
        rc_hint.setObjectName("student_hint")
        rc_hint.setWordWrap(True)
        rc_layout.addWidget(rc_hint)

        self._archived_subjects_layout = QVBoxLayout()
        self._archived_subjects_layout.setSpacing(6)
        rc_layout.addLayout(self._archived_subjects_layout)

        res_btn = QPushButton("Select Subjects to Restore...")
        res_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        res_btn.clicked.connect(self._restore_archived_subjects)
        rc_layout.addWidget(res_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(res_card)

        layout.addStretch()
        return scroll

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
        week_start = today - timedelta(days=today.weekday())
        weekly_stats = self._repo.get_study_subject_stats(week_start, today)
        weekly_by_id = {row["id"]: row for row in weekly_stats}
        sessions = self._repo.get_student_study_sessions_for_range(today, today)
        total_seconds = sum(session.actual_work_s for session in sessions)
        completed = sum(session.status == "completed" for session in sessions)
        session_noun = "session" if len(sessions) == 1 else "sessions"

        self._today_summary.setText(
            f"Today: {format_duration(total_seconds, compact=True)} focused · "
            f"{len(sessions)} {session_noun} · {completed} completed"
        )

        self._update_streak()
        self._populate_student_insights(today)
        self._reload_subject_combo(subjects)
        self._populate_subjects(subjects, by_id, weekly_by_id)
        self._populate_timetable()
        self._populate_planner_tasks()
        self._populate_recent_sessions(sessions, subjects)
        self._update_active_session()
        self._refresh_blocker_status()
        self._populate_blocker_apps()
        self._populate_blocker_websites()
        self._populate_goals(total_seconds, subjects, by_id)
        self._populate_analytics()
        self._populate_history()
        self._populate_archived_subjects()

    def _update_streak(self) -> None:
        streak = 0
        today = date.today()
        for offset in range(365):
            day = today - timedelta(days=offset)
            day_sessions = self._repo.get_student_study_sessions_for_range(day, day)
            if any(s.status in ("completed", "finished_early") for s in day_sessions):
                streak += 1
            else:
                break
        self._streak_number.setText(str(streak))
        if streak == 0:
            self._streak_desc.setText("No study sessions completed yet today. Start your first!")
        elif streak == 1:
            self._streak_desc.setText("1-day streak — great momentum, keep it up!")
        else:
            self._streak_desc.setText(f"{streak} consecutive days with completed study sessions. Fantastic!")

    def _refresh_blocker_status(self) -> None:
        if self._controller.is_active:
            self._blocker_status_badge.setText("ACTIVE ENFORCEMENT")
            self._blocker_status_text.setText(
                f"Distraction blocker is actively enforcing rules for '{self._controller.study_mode or 'study'}'. "
                f"{self._controller.remaining_seconds // 60}m remaining."
            )
        else:
            self._blocker_status_badge.setText("STANDBY")
            self._blocker_status_text.setText(
                "Blocker is on standby. Rules will be enforced automatically when you begin a study session."
            )

    def _populate_goals(self, total_seconds: float, subjects: list[StudySubject], stats: dict[int, dict]) -> None:
        stored_target = self._repo.get_setting("student_daily_target_minutes")
        target_minutes = int(stored_target) if stored_target else (sum(s.daily_target_minutes for s in subjects) or 120)
        target_seconds = target_minutes * 60
        pct = min(100, int((total_seconds / target_seconds * 100))) if target_seconds else 0

        self._goals_primary_progress.setValue(pct)
        self._goals_metric_lbl.setText(
            f"{format_duration(total_seconds, compact=True)} / {format_duration(target_seconds, compact=True)} ({pct}% achieved)"
        )

        # Subject quotas
        self._clear_layout(self._goals_subject_quotas_layout)
        for subj in subjects:
            m = stats.get(subj.id, {})
            act = float(m.get("actual_work_s", 0.0))
            tgt = subj.daily_target_minutes * 60
            spct = min(100, int(act / tgt * 100)) if tgt else 0

            box = QVBoxLayout()
            top = QHBoxLayout()
            top.addWidget(QLabel(subj.name))
            top.addStretch()
            txt = f"{format_duration(act, compact=True)} / {format_duration(tgt, compact=True)} ({spct}%)" if tgt else f"{format_duration(act, compact=True)} (no quota)"
            top.addWidget(QLabel(txt))
            box.addLayout(top)

            if tgt > 0:
                bar = QProgressBar()
                bar.setFixedHeight(6)
                bar.setTextVisible(False)
                bar.setValue(spct)
                box.addWidget(bar)
            self._goals_subject_quotas_layout.addLayout(box)

        # Today's checklist
        self._clear_layout(self._goals_checklist_layout)
        today = date.today()
        blocks = [b for b in self._repo.get_study_blocks(on_date=today) if b.weekday == today.weekday()]
        tasks = [t for t in self._repo.get_study_planner_tasks() if t.due_at.date() == today]

        if not blocks and not tasks:
            self._goals_checklist_layout.addWidget(QLabel("No timetable blocks or deadlines scheduled for today."))
        else:
            for b in blocks:
                cb = QCheckBox(f"Timetable: {b.start_time} · {b.name} ({b.work_minutes * b.intervals}m)")
                cb.setChecked(b.completed_for_date)
                cb.clicked.connect(lambda chk, bid=b.id: self._toggle_block_completed(bid, chk))
                self._goals_checklist_layout.addWidget(cb)
            for t in tasks:
                cb = QCheckBox(f"{t.task_type.title()}: {t.title} (due {t.due_at.strftime('%H:%M')})")
                cb.setChecked(t.is_completed)
                cb.clicked.connect(lambda chk, tid=t.id: self._set_planner_task_completed(tid, chk))
                self._goals_checklist_layout.addWidget(cb)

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
            self._active_status.setText(
                f"Add at least one allowed app in {self._mode_combo.currentText()} focus settings before starting."
            )
            self._open_focus_settings()
            return
        subject_id = self._subject_combo.currentData()
        subject_id = int(subject_id) if subject_id is not None else None
        goal = self._objective_edit.text().strip() or self._mode_combo.currentText()

        started = self._controller.start_session(
            goal=goal,
            work_minutes=self._work_minutes.value(),
            break_minutes=self._break_minutes.value(),
            total_intervals=self._intervals.value(),
            preset=f"{self._work_minutes.value()}/{self._break_minutes.value()}",
            mode=focus_mode,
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
        self._active_status.setText(f"Work interval {current} of {total}")

    def _on_session_completed(self, session) -> None:
        mode_name = dict(STUDY_MODES).get(session.study_mode or "", "Study")
        self._last_session_message = f"Last session {mode_name.lower()}: {session.status.replace('_', ' ')}."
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
        if active:
            subject = self._repo.get_study_subject(self._controller.subject_id) if self._controller.subject_id else None
            parts = [self._controller.goal]
            if subject:
                parts.append(subject.name)
            self._active_title.setText(" · ".join(parts))
            self._active_status.setText(
                f"{self._controller.phase.value.replace('_', ' ').title()} · "
                f"{format_duration(self._controller.remaining_seconds, compact=True)} remaining · "
                f"interval {self._controller.current_interval}/{self._controller.total_intervals}"
            )
            self._pause_btn.setText("Resume" if paused else "Pause")
            self._active_progress.setVisible(True)
        else:
            self._active_title.setText("No study session active")
            self._active_status.setText(
                self._last_session_message or self._next_profile_hint()
            )
            self._pause_btn.setText("Pause")
            self._active_progress.setValue(0)
            self._active_progress.setVisible(False)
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
        ):
            widget.setEnabled(enabled)

    def _open_focus_settings(self) -> None:
        self._controller.focus_manager.set_mode(str(self._mode_combo.currentData()))
        if self._navigate_to_focus:
            self._navigate_to_focus()

    def _next_profile_hint(self) -> str:
        return f"Your next session will use the {self._mode_combo.currentText()} focus profile."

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

        self.switch_to_tab(1)  # Focus Mode tab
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
                    f"{format_duration(break_s, compact=True)} break time"
                    if break_s else "no break"
                )
                subject_name = subject_names.get(block.subject_id, "No subject")
                detail = QLabel(
                    f"{block.start_time} · {block.name or 'Study'} · {subject_name} · "
                    f"{format_duration(work_s, compact=True)} work + {break_text}"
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
                f"{format_duration(target_total * 60, compact=True)} revision target"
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
            f"{format_duration(actual_seconds, compact=True)} focused · "
            f"{format_duration(planned_seconds, compact=True)} planned · "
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
            value = QLabel(format_duration(seconds, compact=True))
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
                    f"{row['name']} {format_duration(row['actual_work_s'], compact=True)}"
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

    def _populate_subjects(
        self,
        subjects: list[StudySubject],
        stats: dict[int, dict],
        weekly_stats: dict[int, dict],
    ) -> None:
        self._clear_layout(self._subjects_layout)
        if not subjects:
            empty = QLabel("Add subjects to see study time and daily targets here.")
            empty.setObjectName("student_hint")
            self._subjects_layout.addWidget(empty)
            return

        for subject in subjects:
            row = QFrame()
            row.setObjectName("student_subject_row")
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(10, 8, 10, 8)
            row_layout.setSpacing(5)
            metric = stats.get(subject.id, {})
            actual = float(metric.get("actual_work_s", 0.0))
            target_seconds = subject.daily_target_minutes * 60
            weekly_metric = weekly_stats.get(subject.id, {})
            weekly_actual = float(weekly_metric.get("actual_work_s", 0.0))
            weekly_target_seconds = subject.weekly_target_minutes * 60
            title_row = QHBoxLayout()
            name = QLabel(subject.name)
            name.setObjectName("student_subject_name")
            title_row.addWidget(name)
            title_row.addStretch()
            daily_text = (
                f"{format_duration(actual, compact=True)} / {format_duration(target_seconds, compact=True)} today"
                if target_seconds else f"{format_duration(actual, compact=True)} today"
            )
            weekly_text = (
                f"{format_duration(weekly_actual, compact=True)} / "
                f"{format_duration(weekly_target_seconds, compact=True)} this week"
                if weekly_target_seconds else f"{format_duration(weekly_actual, compact=True)} this week"
            )
            title_row.addWidget(QLabel(f"{daily_text} · {weekly_text}"))
            archive = QPushButton("Archive")
            archive.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            archive.clicked.connect(lambda _checked=False, sid=subject.id: self._archive_subject(sid))
            title_row.addWidget(archive)
            row_layout.addLayout(title_row)
            if target_seconds:
                progress = QProgressBar()
                progress.setMaximum(100)
                progress.setValue(min(100, int(actual / target_seconds * 100)))
                progress.setTextVisible(False)
                progress.setMaximumHeight(7)
                progress.setAccessibleName(f"{subject.name} daily study target progress")
                row_layout.addWidget(progress)
            if weekly_target_seconds:
                weekly_progress = QProgressBar()
                weekly_progress.setMaximum(100)
                weekly_progress.setValue(min(100, int(weekly_actual / weekly_target_seconds * 100)))
                weekly_progress.setTextVisible(False)
                weekly_progress.setMaximumHeight(7)
                weekly_progress.setAccessibleName(f"{subject.name} weekly study target progress")
                row_layout.addWidget(weekly_progress)
            self._subjects_layout.addWidget(row)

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
                f"{format_duration(session.actual_work_s, compact=True)} focused · "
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
            "You can restore it individually later from Settings or Study Workspace.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._repo.set_study_subject_active(subject_id, False)
        self.on_data_changed()

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            elif item.layout():
                StudentWorkspacePage._clear_layout(item.layout())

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
            QProgressBar {{
                background: {tm.color('border')}; border: none; border-radius: 4px;
            }}
            QProgressBar::chunk {{ background: {tm.color('accent')}; border-radius: 4px; }}
        """)


# Export alias so both StudentWorkspacePage and StudentSpacePage refer to this class
StudentSpacePage = StudentWorkspacePage

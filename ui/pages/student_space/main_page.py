"""
ui/pages/student_space/main_page.py — Primary container for Student Space 2.0.
Provides top tabbed navigation across all 8 sub-views:
1. Overview
2. Focus Mode
3. Distraction Blocker
4. Study Planner
5. Daily Goals
6. Analytics
7. Focus History
8. Settings
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget,
)

from database.repository import Repository
from protection.deep_work import DeepWorkController
from ui.pages.student_space._base import apply_ss_style
from ui.pages.student_space.analytics import AnalyticsTab
from ui.pages.student_space.daily_goals import DailyGoalsTab
from ui.pages.student_space.distraction_blocker import DistractionBlockerTab
from ui.pages.student_space.focus_history import FocusHistoryTab
from ui.pages.student_space.focus_mode import FocusModeTab
from ui.pages.student_space.overview import OverviewTab
from ui.pages.student_space.study_planner import StudyPlannerTab
from ui.pages.student_space.student_settings import StudentSettingsTab
from ui.theme import ThemeManager
from ui.widgets.segmented_control import SegmentedControl


class StudentSpacePage(QWidget):
    """EVAST Student Space 2.0 — Comprehensive Windows Desktop Study Productivity Environment."""

    def __init__(
        self,
        parent=None,
        repo: Optional[Repository] = None,
        controller: Optional[DeepWorkController] = None,
        navigate_to_focus=None,
        notifier=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("student_space_page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._repo = repo or Repository()
        self._controller = controller or DeepWorkController.instance(self._repo)
        self._navigate_to_focus = navigate_to_focus
        self._notifier = notifier

        self._build_ui()

        ThemeManager.instance().theme_changed.connect(lambda _: apply_ss_style(self))
        apply_ss_style(self)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Navigation Top Bar ────────────────────────────────────────
        nav_bar = QFrame(self)
        nav_bar.setObjectName("ss_navbar")
        nav_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nav_layout = QHBoxLayout(nav_bar)
        nav_layout.setContentsMargins(28, 16, 28, 12)
        nav_layout.setSpacing(12)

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
        nav_layout.addWidget(self._seg_control)

        root.addWidget(nav_bar)

        # ── Stacked Views Container ───────────────────────────────────
        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, 1)

        # Initialize tabs
        self._tab_overview = OverviewTab(
            repo=self._repo,
            controller=self._controller,
            navigate_to_focus=self.switch_to_tab_by_name,
            parent=self,
        )
        self._tab_focus = FocusModeTab(
            repo=self._repo,
            controller=self._controller,
            navigate_to_focus_settings=self._open_blocker_settings,
            parent=self,
        )
        self._tab_blocker = DistractionBlockerTab(
            repo=self._repo,
            focus_mgr=self._controller.focus_manager,
            parent=self,
        )
        self._tab_planner = StudyPlannerTab(
            repo=self._repo,
            controller=self._controller,
            on_start_block=self._start_timetable_block,
            parent=self,
        )
        self._tab_goals = DailyGoalsTab(
            repo=self._repo,
            parent=self,
        )
        self._tab_analytics = AnalyticsTab(
            repo=self._repo,
            parent=self,
        )
        self._tab_history = FocusHistoryTab(
            repo=self._repo,
            parent=self,
        )
        self._tab_settings = StudentSettingsTab(
            repo=self._repo,
            parent=self,
        )

        self._stack.addWidget(self._tab_overview)    # 0
        self._stack.addWidget(self._tab_focus)       # 1
        self._stack.addWidget(self._tab_blocker)     # 2
        self._stack.addWidget(self._tab_planner)     # 3
        self._stack.addWidget(self._tab_goals)       # 4
        self._stack.addWidget(self._tab_analytics)   # 5
        self._stack.addWidget(self._tab_history)     # 6
        self._stack.addWidget(self._tab_settings)    # 7

    # ------------------------------------------------------------------
    # Inter-tab navigation
    # ------------------------------------------------------------------
    def _on_tab_changed(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        current_widget = self._stack.currentWidget()
        if hasattr(current_widget, "refresh"):
            current_widget.refresh()

    def switch_to_tab_by_name(self, name: str) -> None:
        name_map = {
            "overview": 0,
            "focus": 1,
            "blocker": 2,
            "planner": 3,
            "goals": 4,
            "analytics": 5,
            "history": 6,
            "settings": 7,
        }
        idx = name_map.get(name.lower(), 0)
        self._seg_control.set_current_index(idx)

    def _open_blocker_settings(self) -> None:
        self.switch_to_tab_by_name("blocker")

    def _start_timetable_block(self, block_id: int) -> None:
        """Prefill and launch a timetable block inside Focus Mode."""
        from datetime import date
        today = date.today()
        block = next(
            (item for item in self._repo.get_study_blocks(on_date=today) if item.id == block_id),
            None,
        )
        if not block:
            return

        self.switch_to_tab_by_name("focus")
        # Apply block parameters to focus mode
        self._tab_focus._work_minutes.setValue(block.work_minutes)
        self._tab_focus._break_minutes.setValue(block.break_minutes)
        self._tab_focus._intervals.setValue(block.intervals)
        self._tab_focus._objective_edit.setText(block.name or "Study Timetable Block")
        if block.subject_id:
            idx = self._tab_focus._subject_combo.findData(block.subject_id)
            if idx >= 0:
                self._tab_focus._subject_combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # MainWindow lifecycle hook
    # ------------------------------------------------------------------
    def on_data_changed(self) -> None:
        """Called automatically by MainWindow when tracking/activity data changes."""
        curr = self._stack.currentWidget()
        if hasattr(curr, "refresh"):
            curr.refresh()
        # Also refresh overview & goals so badges and stats stay in sync
        self._tab_overview.refresh()
        self._tab_goals.refresh()

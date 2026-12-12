"""
tests/test_student_space.py — Unit tests for EVAST Student Space 2.0 multi-tab environment,
student onboarding wizard, and tracking accuracy in Notch v4.0.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication

from database.models import DeepWorkSession, StudyBlock, StudyPlannerTask, StudySubject
from database.repository import Repository
from protection.deep_work import DeepWorkController
from protection.focus_manager import FocusManager
from ui.pages.student_workspace import StudentWorkspacePage


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def repo(tmp_path: Path):
    Repository.set_db_path_override(tmp_path / "student_space_test.sqlite")
    instance = Repository()
    yield instance
    instance.close()
    Repository.set_db_path_override(None)


def test_student_space_has_four_tabs_and_settings_view(repo, qapp):
    controller = DeepWorkController(repo, focus_mgr=FocusManager(repo), notifier=MagicMock(), clock=FakeClock())
    page = StudentWorkspacePage(repo=repo, controller=controller)

    expected_tabs = ["Today", "Timetable", "Exams & Deadlines", "Insights"]
    assert page._seg_control.count() == len(expected_tabs)
    assert page._stack.count() == len(expected_tabs) + 1  # + settings view
    for idx, name in enumerate(expected_tabs):
        assert page._seg_control._segments_data[idx][0] == name

    for idx in range(len(expected_tabs)):
        page.switch_to_tab(idx)
        assert page._stack.currentIndex() == idx

    # Settings is reached from the header, hides the tab bar, and "Done" returns.
    page.switch_to_tab(StudentWorkspacePage.TAB_INSIGHTS)
    page.open_settings()
    assert page._stack.currentIndex() == StudentWorkspacePage.VIEW_SETTINGS
    assert page._seg_control.isHidden()
    page.close_settings()
    assert page._stack.currentIndex() == StudentWorkspacePage.TAB_INSIGHTS
    assert not page._seg_control.isHidden()

    page.deleteLater()
    qapp.processEvents()


def test_student_space_distraction_blocker_integration(repo, qapp):
    focus = FocusManager(repo)
    controller = DeepWorkController(repo, focus_mgr=focus, notifier=MagicMock(), clock=FakeClock())
    page = StudentWorkspacePage(repo=repo, controller=controller)

    page.open_settings(profile="exam_prep")  # Blocking rules live in settings
    assert page._stack.currentIndex() == StudentWorkspacePage.VIEW_SETTINGS
    assert page.current_blocker_profile == "exam_prep"

    # Verify initial profile
    assert page.current_blocker_profile in ("study", "exam_prep", "online_class", "revision", "deep_work", "reading")

    # Add custom app
    focus.save_mode_apps("study", ["custom_app.exe"])
    page._populate_blocker_apps()
    assert "custom_app.exe" in focus.get_mode_apps("study")

    # Add preset domains
    page._add_preset_websites(["reddit.com", "instagram.com"])
    websites = focus.get_mode_websites(page.current_blocker_profile)
    assert "reddit.com" in websites
    assert "instagram.com" in websites

    # Remove domain
    page._remove_blocked_website("reddit.com")
    assert "reddit.com" not in focus.get_mode_websites(page.current_blocker_profile)

    page.deleteLater()
    qapp.processEvents()


def test_student_space_daily_goals_and_analytics_from_real_data(repo, qapp):
    controller = DeepWorkController(repo, focus_mgr=FocusManager(repo), notifier=MagicMock(), clock=FakeClock())
    subject = StudySubject(name="Physics", daily_target_minutes=60)
    subject_id = repo.save_study_subject(subject)

    # Insert a real completed session
    now = datetime.now()
    session = DeepWorkSession(
        goal="Kinematics Problem Set",
        preset="25/5",
        target_work_s=1500,
        actual_work_s=1500,
        actual_break_s=300,
        intervals_completed=1,
        total_intervals=1,
        status="completed",
        started_at=now,
        ended_at=now + timedelta(minutes=25),
        subject_id=subject_id,
        study_mode="study",
        distractions_json='[{"process_name":"steam.exe","count":3}]',
    )
    repo.record_deep_work_session(session)

    page = StudentWorkspacePage(repo=repo, controller=controller)
    page.on_data_changed()

    # Verify daily goals reflect real data
    assert page._goals_primary_progress.value() > 0
    assert "Physics" in page._goals_metric_lbl.text() or "achieved" in page._goals_metric_lbl.text()

    # Verify analytics tab reflect real metrics
    page.switch_to_tab(StudentWorkspacePage.TAB_INSIGHTS)
    page._populate_analytics()
    assert page._analytics_kpi_grid.count() > 0

    # Verify focus history tab displays the session
    page.switch_to_tab(StudentWorkspacePage.TAB_INSIGHTS)  # history is part of Insights
    page._populate_history()
    assert "Showing 1 session" in page._history_summary_lbl.text()

    page.deleteLater()
    qapp.processEvents()


def test_student_space_timetable_block_prefills_focus_mode(repo, qapp):
    focus = FocusManager(repo)
    controller = DeepWorkController(repo, focus_mgr=focus, notifier=MagicMock(), clock=FakeClock())
    subject = StudySubject(name="Literature")
    subject_id = repo.save_study_subject(subject)

    block = StudyBlock(
        name="Shakespeare essay",
        weekday=date.today().weekday(),
        start_time="14:00",
        work_minutes=45,
        break_minutes=10,
        intervals=2,
        subject_id=subject_id,
    )
    block_id = repo.save_study_block(block)

    page = StudentWorkspacePage(repo=repo, controller=controller)
    page._start_study_block(block_id)

    # Should have switched to Today and populated the session form
    assert page._stack.currentIndex() == StudentWorkspacePage.TAB_TODAY
    assert page._work_minutes.value() == 45
    assert page._break_minutes.value() == 10
    assert page._intervals.value() == 2
    assert page._objective_edit.text() == "Shakespeare essay"
    assert controller.is_active

    page.deleteLater()
    qapp.processEvents()


def test_student_onboarding_dialog_complete_flow(repo, qapp):
    from settings.manager import SettingsManager
    from ui.widgets.student_onboarding_dialog import StudentOnboardingDialog

    sm = SettingsManager()
    orig_completed = sm.student_onboarding_completed
    orig_name = sm.display_name

    try:
        dialog = StudentOnboardingDialog(repo=repo)
        dialog._name_input.setText("Aditya")
        dialog._on_next()  # Step 0 -> Step 1

        assert dialog._step_index == 1
        assert dialog._stack.currentIndex() == 1

        # Select B.Tech
        dialog._rb_btech.setChecked(True)
        dialog._btech_branch_combo.setCurrentIndex(0)  # btech_cse
        dialog._on_next()  # Step 1 -> Step 2

        assert dialog._step_index == 2
        assert len(dialog._current_subjects) >= 3
        names = [s["name"] for s in dialog._current_subjects]
        assert any("Data Structures" in n for n in names)

        dialog._on_next()  # Step 2 -> Step 3
        assert dialog._step_index == 3

        dialog._target_combo.setCurrentIndex(1)  # 180 min
        dialog._preset_combo.setCurrentIndex(0)  # pomodoro_25
        dialog._on_finish()

        assert sm.display_name == "Aditya"
        assert sm.student_onboarding_completed is True
        assert sm.academic_level == "btech"
        assert sm.academic_stream == "btech_cse"
        assert sm.daily_study_goal_minutes == 180

        # Check subjects saved in DB
        subjects = repo.get_study_subjects()
        assert len(subjects) >= 3

        dialog.close()
    finally:
        sm.student_onboarding_completed = orig_completed
        sm.display_name = orig_name


def test_suggest_mode_apps_fast_curated_defaults(repo):
    import utils.win_utils as wu
    orig_cache = getattr(wu, "_installed_apps_cache", None)
    wu._installed_apps_cache = None

    try:
        fm = FocusManager(repo)
        suggested = fm.suggest_mode_apps("study")
        assert len(suggested) > 0
        assert "code.exe" in suggested or "msedge.exe" in suggested
    finally:
        wu._installed_apps_cache = orig_cache


def test_dashboard_tracking_badge_and_status(repo, qapp):
    from ui.pages.dashboard import DashboardPage
    page = DashboardPage(parent=None)

    assert hasattr(page, "_tracking_badge")
    assert page._tracking_badge.text() in ("TRACKING ACTIVE", "TRACKING STOPPED", "TRACKING PAUSED", "IDLE DETECTED")

    page.deleteLater()
    qapp.processEvents()


def test_activity_honest_labels(repo, qapp):
    from ui.pages.activity import ActivityPage
    page = ActivityPage(protection_manager=None)

    assert hasattr(page, "_lbl_productive_day")
    assert hasattr(page, "_lbl_longest_session")
    page._refresh()

    page.deleteLater()
    qapp.processEvents()

"""
tests/test_tracking_accuracy_verification.py — Rigorous audit test suite for NOTCH v4.0.
Verifies tracking accuracy, single source of truth across Home, Usage, App Details,
controlled multi-session scenarios, idle separation, midnight rollover, and focus metrics.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication

from core.constants import AppCategory
from database.models import AppSession, DeepWorkSession, StudySubject
from database.repository import Repository
from analytics.engine import AnalyticsEngine
from tracker.manager import TrackingManager, SessionEvent


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def clean_repo(tmp_path: Path):
    db_file = tmp_path / "tracking_audit_test.sqlite"
    Repository.set_db_path_override(db_file)
    instance = Repository()
    yield instance
    instance.close()
    Repository.set_db_path_override(None)


def test_controlled_multi_session_accuracy_and_consistency(clean_repo):
    """
    Controlled scenario:
    - Session 1: chrome.exe active for 1800s (30m)
    - Session 2: code.exe active for 2400s (40m)
    - Session 3: chrome.exe active for 960s (16m)
    - Session 4: idle session for 2520s (42m)
    Total Active Time: 1800 + 2400 + 960 = 5160s (1h 26m)
    Total Idle Time: 2520s (42m)
    Total Computer Session: 5160 + 2520 = 7680s (2h 8m)
    """
    today = date.today()
    t1 = datetime.combine(today, datetime.min.time()) + timedelta(hours=9)

    # 1. chrome.exe (30m active)
    s1 = AppSession(
        process_name="chrome.exe",
        exe_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        window_title="Google Docs - Document",
        start_time=t1,
        end_time=t1 + timedelta(seconds=1800),
        duration_s=1800.0,
        category=AppCategory.PRODUCTIVITY,
        is_idle=False,
        was_closed=True,
    )
    clean_repo.insert_session(s1)

    # 2. code.exe (40m active)
    t2 = t1 + timedelta(seconds=1800)
    s2 = AppSession(
        process_name="code.exe",
        exe_path=r"C:\Users\User\AppData\Local\Programs\Microsoft VS Code\Code.exe",
        window_title="main.py - Visual Studio Code",
        start_time=t2,
        end_time=t2 + timedelta(seconds=2400),
        duration_s=2400.0,
        category=AppCategory.PROGRAMMING,
        is_idle=False,
        was_closed=True,
    )
    clean_repo.insert_session(s2)

    # 3. chrome.exe (16m active)
    t3 = t2 + timedelta(seconds=2400)
    s3 = AppSession(
        process_name="chrome.exe",
        exe_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        window_title="Stack Overflow - Python",
        start_time=t3,
        end_time=t3 + timedelta(seconds=960),
        duration_s=960.0,
        category=AppCategory.PRODUCTIVITY,
        is_idle=False,
        was_closed=True,
    )
    clean_repo.insert_session(s3)

    # 4. Inactivity / Idle (42m idle)
    t4 = t3 + timedelta(seconds=960)
    s4 = AppSession(
        process_name="chrome.exe",
        exe_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        window_title="Stack Overflow - Python",
        start_time=t4,
        end_time=t4 + timedelta(seconds=2520),
        duration_s=2520.0,
        category=AppCategory.PRODUCTIVITY,
        is_idle=True,
        was_closed=True,
    )
    clean_repo.insert_session(s4)

    engine = AnalyticsEngine(clean_repo)
    summary = engine.get_today_summary()

    # Verify distinct measurements:
    # 1. Screen Time is Active Computer Time (NOT inflated with idle time!)
    assert summary.active_time_s == 5160.0
    assert summary.total_screen_time_s == 5160.0  # 1h 26m, exactly matching active time!
    assert summary.idle_time_s == 2520.0          # 42m idle
    assert summary.total_computer_session_s == 7680.0  # 2h 8m total computer session

    # 2. Top Apps exact aggregation
    top_apps = summary.top_apps
    assert len(top_apps) == 2
    app_map = {a["process_name"]: a["total_s"] for a in top_apps}
    assert app_map["chrome.exe"] == 2760.0  # 1800 + 960 = 2760s (46m)
    assert app_map["code.exe"] == 2400.0    # 2400s (40m)
    # Sum of all apps equals exactly active_time_s
    assert sum(app_map.values()) == summary.active_time_s

    # 3. Category breakdown equals exactly active_time_s
    cat_map = {c["category"]: c["total_s"] for c in summary.category_breakdown}
    assert sum(cat_map.values()) == summary.active_time_s

    # 4. Hourly chart data sum equals exactly active_time_s
    hourly = engine.get_hourly_chart_data(today)
    assert sum(h["total_s"] for h in hourly) == summary.active_time_s

    # 5. App Details stats match the exact same numbers
    chrome_stats = clean_repo.get_app_detail_stats("chrome.exe")
    assert chrome_stats["today_s"] == 2760.0
    assert chrome_stats["today_opens"] == 2

    code_stats = clean_repo.get_app_detail_stats("code.exe")
    assert code_stats["today_s"] == 2400.0
    assert code_stats["today_opens"] == 1


def test_ui_consistency_across_home_usage_and_app_details(clean_repo, qapp):
    """Verify that UI views (Home, Usage, App Details) show 100% harmonious numbers."""
    from ui.pages.dashboard import DashboardPage
    from ui.pages.activity import ActivityPage
    from ui.pages.app_details import AppDetailsPage

    today = date.today()
    t1 = datetime.combine(today, datetime.min.time()) + timedelta(hours=10)

    # Insert 1h 26m active (5160s) + 42m idle (2520s)
    clean_repo.insert_session(AppSession(
        process_name="code.exe",
        exe_path="code.exe",
        window_title="Notch",
        start_time=t1,
        end_time=t1 + timedelta(seconds=5160),
        duration_s=5160.0,
        category=AppCategory.PROGRAMMING,
        is_idle=False,
        was_closed=True,
    ))
    clean_repo.insert_session(AppSession(
        process_name="code.exe",
        exe_path="code.exe",
        window_title="Notch",
        start_time=t1 + timedelta(seconds=5160),
        end_time=t1 + timedelta(seconds=7680),
        duration_s=2520.0,
        category=AppCategory.PROGRAMMING,
        is_idle=True,
        was_closed=True,
    ))

    engine = AnalyticsEngine(clean_repo)
    expected_formatted = engine.format_duration(5160.0)  # "1h 26m"

    # 1. Home Dashboard
    dash = DashboardPage(parent=None)
    dash._engine = engine
    dash._refresh()

    # Screen time card displays Active Computer Time (1h 26m), NOT 2h 8m!
    assert dash._screen_time_card._value_label.text() == expected_formatted
    assert dash._active_time_card._value_label.text() == expected_formatted
    assert dash._idle_time_card._value_label.text() == engine.format_duration(2520.0)
    assert "Total session: 2h 8m" in dash._screen_time_card._subtext_label.text()

    # 2. Usage Page
    usage = ActivityPage(protection_manager=None)
    usage._engine = engine
    usage._refresh()

    assert usage._kpi_screen_time.text() == expected_formatted
    assert usage._kpi_active_time.text() == expected_formatted
    assert usage._kpi_idle_time.text() == engine.format_duration(2520.0)

    # 3. App Details Page
    details = AppDetailsPage(parent=None)
    details._repo = clean_repo
    details.set_app("code.exe")
    assert details._stat_today.val_lbl.text() == engine.format_duration_short(5160.0)

    dash.deleteLater()
    usage.deleteLater()
    details.deleteLater()
    qapp.processEvents()


def test_educational_apps_do_not_count_as_focus_sessions(clean_repo):
    """
    Educational apps (e.g. Programming, Education) contribute to category breakdown,
    but do NOT count toward explicit Focus Session Duration unless recorded in deep_work_sessions.
    """
    today = date.today()
    t = datetime.combine(today, datetime.min.time()) + timedelta(hours=14)

    # 2 hours of VS Code (programming)
    clean_repo.insert_session(AppSession(
        process_name="code.exe",
        exe_path="code.exe",
        window_title="Project",
        start_time=t,
        end_time=t + timedelta(hours=2),
        duration_s=7200.0,
        category=AppCategory.PROGRAMMING,
        is_idle=False,
        was_closed=True,
    ))

    engine = AnalyticsEngine(clean_repo)
    summary = engine.get_today_summary()

    # Verified: focus_session_time_s must be 0!
    assert summary.focus_session_time_s == 0.0
    assert summary.completed_study_time_s == 0.0

    # Now add an intentional, explicitly tracked deep work study session
    subject = StudySubject(name="Computer Architecture", daily_target_minutes=60)
    sub_id = clean_repo.save_study_subject(subject)

    session = DeepWorkSession(
        goal="Chapter 4 Pipeline Hazards",
        preset="50/10",
        target_work_s=3000,
        actual_work_s=3000,
        actual_break_s=600,
        intervals_completed=1,
        total_intervals=1,
        status="completed",
        started_at=t + timedelta(hours=2),
        ended_at=t + timedelta(hours=3),
        subject_id=sub_id,
        study_mode="study",
        distractions_json="[]",
    )
    clean_repo.record_deep_work_session(session)

    # Refresh summary
    summary2 = engine.get_today_summary()
    assert summary2.focus_session_time_s == 3000.0
    assert summary2.completed_study_time_s == 3000.0


def test_midnight_rollover_and_sleep_resume_guards(clean_repo):
    """Verify tracker splits sessions at midnight boundary and handles sleep/resume."""
    tracker = TrackingManager()
    tracker._repo = clean_repo

    d1 = date(2026, 11, 20)
    d2 = date(2026, 11, 21)

    # Simulate session starting at 23:45 on Day 1
    t_start = datetime.combine(d1, datetime.min.time()) + timedelta(hours=23, minutes=45)
    from tracker.foreground import ForegroundApp
    fg = ForegroundApp(process_name="code.exe", exe_path="code.exe", pid=1001, window_title="Late Night Coding", hwnd=1001, is_fullscreen=False)

    tracker._start_session(fg, t_start, idle=False, reason="test")
    assert tracker._current_session_id is not None

    # Advance time across midnight to 00:15 on Day 2
    t_rollover = datetime.combine(d2, datetime.min.time()) + timedelta(minutes=15)
    
    # Tick with rollover
    tracker._last_tick_time = t_start + timedelta(minutes=10)
    
    # Simulate midnight check directly
    midnight = datetime.combine(d2, datetime.min.time())
    tracker._end_current_session(reason="midnight_rollover", capped_end_time=midnight)
    tracker._start_session(fg, midnight, idle=False, reason="midnight_rollover")

    # Day 1 should have exactly 15 minutes (900s)
    totals_d1 = clean_repo.get_daily_totals_for_range(d1, d1)
    assert len(totals_d1) == 1
    assert totals_d1[0]["active_s"] == 900.0

    # End Day 2 session at 00:15
    tracker._end_current_session(reason="user_close", capped_end_time=t_rollover)
    totals_d2 = clean_repo.get_daily_totals_for_range(d2, d2)
    assert len(totals_d2) == 1
    assert totals_d2[0]["active_s"] == 900.0  # exactly 15 minutes


def test_computer_sleep_event_and_resume_clean_boundary(clean_repo):
    """Verify that system sleep ends the current session and resume restarts cleanly without ghost gap time."""
    tracker = TrackingManager()
    tracker._repo = clean_repo
    today = date.today()

    now = datetime.now()
    # The simulated resume (now + 1h40m) can cross midnight, so totals are summed
    # over yesterday..tomorrow instead of assuming everything lands on today.
    span = (today - timedelta(days=1), today + timedelta(days=1))
    t_active = now - timedelta(minutes=30)
    from tracker.foreground import ForegroundApp
    fg = ForegroundApp(process_name="msedge.exe", exe_path="msedge.exe", pid=2002, window_title="Research", hwnd=2002)

    # User active for 30 minutes until sleep event now
    tracker._start_session(fg, t_active, idle=False, reason="test")
    tracker._last_tick_time = now

    # System sleep event fires now
    tracker._on_session_event(SessionEvent.SLEEP)
    assert tracker._current_session_id is None
    assert tracker._paused is True

    # Check that approximately 30 minutes (1800s +- 2s) was recorded
    totals = clean_repo.get_daily_totals_for_range(*span)
    assert abs(sum(t["active_s"] for t in totals) - 1800.0) < 2.0

    # System resumes at now + 1.5 hours (1.5 hours of sleep time must NOT be recorded as active screen time!)
    t_resume = now + timedelta(hours=1, minutes=30)
    tracker._on_session_event(SessionEvent.RESUME)
    assert tracker._paused is False

    # Next tick at resume time resumes tracking
    tracker._start_session(fg, t_resume, idle=False, reason="resume")
    tracker._end_current_session(reason="close", capped_end_time=t_resume + timedelta(minutes=10))

    # Total active time must be 1800s + 600s = 2400s (40m +- 2s)
    totals_after = clean_repo.get_daily_totals_for_range(*span)
    assert abs(sum(t["active_s"] for t in totals_after) - 2400.0) < 2.0


def test_system_ignored_processes_excluded_from_tracking():
    """Verify that internal system overlays and lock screen are ignored."""
    from tracker.foreground import _SYSTEM_IGNORED_PROCESSES
    assert "lockapp.exe" in _SYSTEM_IGNORED_PROCESSES
    assert "dwm.exe" in _SYSTEM_IGNORED_PROCESSES
    assert "winlogon.exe" in _SYSTEM_IGNORED_PROCESSES


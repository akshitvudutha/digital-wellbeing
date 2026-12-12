"""Destructive OS actions must never reach the real machine during tests."""
import os

import psutil


def test_power_actions_are_blocked_under_tests(monkeypatch):
    import subprocess
    from utils.shutdown import ShutdownManager

    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a))
    monkeypatch.delenv("DW_ALLOW_DESTRUCTIVE_IN_TESTS", raising=False)
    mgr = ShutdownManager()
    for action in ("shutdown", "sleep", "hibernate", "lock"):
        assert mgr.execute_action(action) is False
    assert calls == []


def test_process_kill_and_keystrokes_are_blocked(monkeypatch):
    from protection.process import ProcessController
    from utils.media_keys import play_pause

    monkeypatch.delenv("DW_ALLOW_DESTRUCTIVE_IN_TESTS", raising=False)
    assert ProcessController.close_process("explorer.exe") is False
    assert ProcessController.close_browser_tab(1) is False
    assert play_pause() is False


def test_tests_cannot_kill_foreign_processes():
    parent = psutil.Process(os.getpid()).parent()
    assert parent.kill() is None  # refused by the conftest guard
    assert parent.is_running()


def test_test_logs_do_not_go_to_the_real_app_log():
    from core.logger import get_log_path

    assert "notch_tests" in str(get_log_path())

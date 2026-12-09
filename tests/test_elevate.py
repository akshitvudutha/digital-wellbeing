"""Tests for the UAC hosts-helper bridge and Focus Mode's elevation fallback."""
from __future__ import annotations

import sys
import threading

import pytest

import protection.focus_manager as focus_manager_module
import utils.elevate as elevate
from protection.focus_manager import FocusManager


class FakeRepository:
    def get_setting(self, _key: str):
        return None

    def set_setting(self, _key: str, _value: str) -> None:
        pass


class PermissionDeniedBlocker:
    """Behaves like WebsiteBlocker when Notch is not running as administrator."""

    def __init__(self, *_args, **_kwargs):
        self.last_failure_needs_elevation = False
        self.external_blocks = []
        self.external_unblocks = 0

    @staticmethod
    def clean_domain(domain):
        return domain.strip().lower() if domain else None

    def cleanup_orphaned_blocks(self):
        return False

    def block_websites(self, _domains):
        self.last_failure_needs_elevation = True
        return False, "Administrator privileges required to modify hosts file"

    def unblock_all(self):
        self.last_failure_needs_elevation = True
        return False, "Permission denied"

    def note_external_block(self, domains):
        self.external_blocks.append(list(domains))

    def note_external_unblock(self):
        self.external_unblocks += 1


def test_helper_command_from_source_runs_main_py(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    exe, params = elevate._helper_command("apply", ["youtube.com", "reddit.com"])
    assert exe == sys.executable
    assert "main.py" in params
    assert '--elevated-helper --action apply --domains "youtube.com,reddit.com"' in params


def test_helper_command_when_frozen_uses_notch_exe(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    exe, params = elevate._helper_command("remove", [])
    assert exe == sys.executable
    assert params == "--elevated-helper --action remove"


def test_elevation_is_skipped_in_test_mode():
    assert elevate.run_elevated_hosts_action("apply", ["youtube.com"]) is False


def test_unknown_action_is_rejected():
    with pytest.raises(ValueError):
        elevate.run_elevated_hosts_action("format-c-drive")


@pytest.fixture
def denied_focus_manager(monkeypatch, qapp):
    monkeypatch.setattr(focus_manager_module, "WebsiteBlocker", PermissionDeniedBlocker)
    calls = []

    def fake_async(action, domains=(), callback=None):
        calls.append((action, list(domains)))
        if callback is not None:
            callback(True)
        return threading.Thread()

    monkeypatch.setattr(elevate, "run_elevated_hosts_action_async", fake_async)
    manager = FocusManager(FakeRepository())
    manager._run_enforcement_scan = lambda: None
    yield manager, calls
    if manager.is_active:
        manager._timer.stop()


def test_focus_start_and_stop_fall_back_to_elevated_helper(denied_focus_manager):
    manager, calls = denied_focus_manager
    manager.add_mode_website("custom", "youtube.com")
    manager.set_mode("custom")

    assert manager.start_focus(15)
    action, domains = calls[0]
    assert action == "apply"
    assert "youtube.com" in domains
    assert manager._website_blocker.external_blocks == [domains]

    assert manager.stop_focus()
    assert calls[-1] == ("remove", [])
    assert manager._website_blocker.external_unblocks == 1


def test_no_elevation_when_direct_write_succeeds(monkeypatch, qapp):
    calls = []
    monkeypatch.setattr(
        elevate, "run_elevated_hosts_action_async",
        lambda *a, **k: calls.append(a) or threading.Thread(),
    )
    # The autouse conftest fixture installs a blocker whose writes always succeed.
    manager = FocusManager(FakeRepository())
    manager._run_enforcement_scan = lambda: None
    manager.add_mode_website("custom", "youtube.com")
    manager.set_mode("custom")
    assert manager.start_focus(15)
    assert manager.stop_focus()
    assert calls == []

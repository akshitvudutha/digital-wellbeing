"""Hard safety switch for destructive OS actions.

Notch can shut down / sleep / lock the PC, kill processes and send keystrokes.
None of that may ever happen against the real machine while the automated test
suite (or any DW_TEST_MODE run) is executing: a test that reaches the real
enforcement path would close the developer's open apps.

Every destructive primitive calls ``destructive_actions_blocked(...)`` first.
Tests that deliberately exercise an executor must opt in with
``DW_ALLOW_DESTRUCTIVE_IN_TESTS=1`` *and* fake the underlying OS call.
"""
from __future__ import annotations

import os
import sys

from core.logger import logger


def running_under_tests() -> bool:
    return os.environ.get("DW_TEST_MODE") == "1" or "pytest" in sys.modules


def destructive_actions_blocked(what: str) -> bool:
    """True (and logs) when a destructive action must not touch the real machine."""
    if not running_under_tests():
        return False
    if os.environ.get("DW_ALLOW_DESTRUCTIVE_IN_TESTS") == "1":
        return False
    logger.warning("[SAFE_MODE] Blocked destructive action during tests: %s", what)
    return True

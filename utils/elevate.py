"""
utils/elevate.py — Run Notch's privileged hosts-file helper through a UAC prompt.

Notch itself always runs as the standard user (app.manifest: asInvoker). Only the
short-lived helper process (`main.py --elevated-helper`) asks Windows for
administrator rights, applies or removes the Notch hosts block, and exits.

These calls block until the user answers the UAC prompt, so callers must run
them off the Qt UI thread (see `run_elevated_hosts_action_async`).
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple

from core.logger import logger

# Windows error raised by ShellExecuteEx when the user declines the UAC prompt.
ERROR_CANCELLED = 1223
# How long to wait for the user to answer the prompt and the helper to finish.
_HELPER_TIMEOUT_MS = 120_000

_VALID_ACTIONS = ("apply", "remove")

# Serializes helper launches so an "apply" and a quick "remove" never race.
_helper_lock = threading.Lock()


def _helper_command(action: str, domains: List[str]) -> Tuple[str, str]:
    """Return (executable, parameters) that start the elevated helper."""
    args = f"--elevated-helper --action {action}"
    if domains:
        args += f' --domains "{",".join(domains)}"'

    if getattr(sys, "frozen", False):
        # Packaged build: the executable is Notch itself.
        return sys.executable, args

    main_py = Path(__file__).resolve().parents[1] / "main.py"
    return sys.executable, f'"{main_py}" {args}'


def run_elevated_hosts_action(action: str, domains: Iterable[str] = ()) -> bool:
    """
    Launch the elevated helper and wait for it. Returns True only when the helper
    ran with administrator rights and reported success. Returns False when the
    user cancels UAC, the helper fails, or this is a test/non-Windows environment.
    """
    if action not in _VALID_ACTIONS:
        raise ValueError(f"Unknown elevated hosts action: {action!r}")
    if os.environ.get("DW_TEST_MODE") == "1" or "pytest" in sys.modules:
        logger.debug("[ELEVATE] Skipping UAC helper in test mode.")
        return False
    if sys.platform != "win32":
        return False

    # Only pass strictly validated domains across the privilege boundary.
    from protection.website_blocker import WebsiteBlocker

    clean: List[str] = []
    for d in domains:
        c = WebsiteBlocker.clean_domain(d)
        if c and c not in clean:
            clean.append(c)
    if action == "apply" and not clean:
        return False

    try:
        import pywintypes
        import win32event
        import win32process
        from win32com.shell import shell, shellcon
    except ImportError as exc:
        logger.warning("[ELEVATE] pywin32 unavailable, cannot request elevation: %s", exc)
        return False

    exe, params = _helper_command(action, clean)
    with _helper_lock:
        try:
            info = shell.ShellExecuteEx(
                fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_NO_CONSOLE,
                lpVerb="runas",
                lpFile=exe,
                lpParameters=params,
                nShow=0,
            )
        except pywintypes.error as exc:
            if exc.winerror == ERROR_CANCELLED:
                logger.info("[ELEVATE] User declined the UAC prompt for hosts action '%s'.", action)
            else:
                logger.warning("[ELEVATE] Failed to launch elevated helper: %s", exc)
            return False

        handle = info.get("hProcess")
        if not handle:
            logger.warning("[ELEVATE] Elevated helper started without a process handle.")
            return False
        try:
            wait = win32event.WaitForSingleObject(handle, _HELPER_TIMEOUT_MS)
            if wait != win32event.WAIT_OBJECT_0:
                logger.warning("[ELEVATE] Elevated helper did not finish in time.")
                return False
            code = win32process.GetExitCodeProcess(handle)
        finally:
            handle.Close()

    ok = code == 0
    logger.info("[ELEVATE] Elevated hosts action '%s' finished (exit=%s).", action, code)
    return ok


def run_elevated_hosts_action_async(
    action: str,
    domains: Iterable[str] = (),
    callback: Optional[Callable[[bool], None]] = None,
) -> threading.Thread:
    """Run `run_elevated_hosts_action` on a daemon thread; `callback(ok)` runs on that thread."""
    domain_list = list(domains)

    def worker() -> None:
        try:
            ok = run_elevated_hosts_action(action, domain_list)
        except Exception as exc:  # never let a helper failure kill the thread silently
            logger.error("[ELEVATE] Elevated hosts action crashed: %s", exc, exc_info=True)
            ok = False
        if callback is not None:
            try:
                callback(ok)
            except Exception as exc:
                logger.error("[ELEVATE] Elevation callback failed: %s", exc, exc_info=True)

    t = threading.Thread(target=worker, daemon=True, name=f"NotchElevate-{action}")
    t.start()
    return t

"""Keep automated desktop tests isolated from user data and Windows hosts."""
from __future__ import annotations

import os
import sys
import tempfile

# Set before any app module is imported: tests must never write the real Notch
# log, and every destructive OS action must stay in safe mode.
os.environ["DW_TEST_MODE"] = "1"
os.environ.setdefault("DW_LOG_PATH", os.path.join(tempfile.gettempdir(), "notch_tests", "test_run.log"))

import psutil
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(autouse=True)
def never_touch_real_processes(monkeypatch):
    """Belt and braces: tests may only kill processes they started themselves."""
    me = os.getpid()
    real_kill, real_terminate = psutil.Process.kill, psutil.Process.terminate

    def _own_child(proc) -> bool:
        try:
            return proc.pid in {c.pid for c in psutil.Process(me).children(recursive=True)}
        except Exception:
            return False

    def guarded(real):
        def _call(self, *a, **k):
            if _own_child(self):
                return real(self, *a, **k)
            return None  # refuse silently: never kill the developer's apps
        return _call

    monkeypatch.setattr(psutil.Process, "kill", guarded(real_kill))
    monkeypatch.setattr(psutil.Process, "terminate", guarded(real_terminate))
    try:
        import win32api

        monkeypatch.setattr(win32api, "keybd_event", lambda *a, **k: None)
    except ImportError:
        pass
    yield


@pytest.fixture(scope="session")
def qapp():
    """Session-wide QApplication instance for all headless Qt tests."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


def _write_text_pdf(path, text: str):
    """
    Write a one-page A4 PDF whose text is extractable on any Qt platform.

    QPdfWriter needs a real font, and the headless "offscreen" platform has none,
    so PDFs drawn with it contain no text there. This uses the built-in
    Helvetica font, which PDF readers provide without embedding.
    """
    backslash = chr(92)
    escaped = "".join(backslash + ch if ch in "()" + backslash else ch for ch in text)
    stream = f"BT /F1 12 Tf 72 760 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))
    return path


@pytest.fixture
def make_text_pdf():
    """Factory fixture: make_text_pdf(path, text) -> path of a one-page text PDF."""
    return _write_text_pdf


@pytest.fixture(autouse=True)
def isolate_user_database_and_focus_blocking(monkeypatch, tmp_path):
    """Route implicit repositories to per-test storage and stub Focus hosts I/O."""
    from database.repository import Repository
    from protection.website_blocker import WebsiteBlocker as RealWebsiteBlocker
    from protection.windows_hello import HelloAvailability, WindowsHelloAuth
    import protection.focus_manager as focus_manager_module

    test_db = tmp_path / "notch_test.db"
    monkeypatch.setenv("DW_DB_PATH", str(test_db))
    monkeypatch.setenv("DW_TEST_MODE", "1")
    Repository.set_db_path_override(None)

    class IsolatedWebsiteBlocker:
        def __init__(self, *_args, **_kwargs):
            self._active_domains = set()

        @staticmethod
        def clean_domain(domain):
            return RealWebsiteBlocker.clean_domain(domain)

        @property
        def is_active(self):
            return bool(self._active_domains)

        @property
        def is_blocking_active(self):
            return self.is_active

        def cleanup_orphaned_blocks(self):
            return True

        def block_websites(self, domains):
            self._active_domains.update(domains)
            return True, "Isolated test blocker"

        def unblock_all(self):
            self._active_domains.clear()
            return True, "Isolated test blocker"

    monkeypatch.setattr(focus_manager_module, "WebsiteBlocker", IsolatedWebsiteBlocker)
    # Automated UI tests do not need host biometric hardware. Keep WinRT out of
    # the headless suite; mapping behavior is covered independently.
    monkeypatch.setattr(
        WindowsHelloAuth,
        "check_availability",
        lambda self: HelloAvailability.UNAVAILABLE,
    )
    monkeypatch.setattr(
        WindowsHelloAuth,
        "_query_availability",
        staticmethod(lambda: HelloAvailability.UNAVAILABLE),
    )
    yield

    instance = Repository._instance
    if instance is not None:
        instance.close()
    Repository.set_db_path_override(None)

import sys
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication
from database.repository import Repository
from ui.main_window import MainWindow
from tracker.manager import TrackingManager
from tracker.sleepguard import SleepGuardController


def test_startup_smoke(tmp_path):
    Repository.set_db_path_override(tmp_path / "startup_smoke.db")
    app = QApplication.instance() or QApplication(sys.argv)

    # Initialize Core Components
    tracker = TrackingManager()
    sleepguard = SleepGuardController()

    # Initialize UI
    window = MainWindow(tracker=tracker, sleepguard=sleepguard)

    # Verify the window can be created without throwing exceptions
    assert window is not None
    assert tracker is not None
    assert sleepguard is not None

    # Clean up completely so live widgets do not leak across subsequent tests
    window.cleanup_on_exit()
    tracker.stop()
    sleepguard.stop()
    window.close()
    window.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    Repository.set_db_path_override(None)

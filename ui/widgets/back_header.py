"""
back_header.py — Reusable navigation header with a Back button.
"""

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget


class BackHeader(QWidget):
    """
    A reusable header component containing a Back button and page titles.
    Emits `back_requested` when the back button is clicked.
    """
    back_requested = Signal()

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self._title = title
        self._subtitle = subtitle
        self._setup_ui()

        from ui.theme import ThemeManager
        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Back Button (SVG arrow icon, keyboard-accessible)
        self._back_btn = QPushButton()
        self._back_btn.setObjectName("back_btn")
        self._back_btn.setProperty("mouse_focus_clears", True)
        self._back_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._back_btn.setFixedSize(34, 34)
        self._back_btn.setIconSize(QSize(18, 18))
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.setToolTip("Back")
        self._back_btn.setAccessibleName("Back")
        self._back_btn.clicked.connect(self.back_requested.emit)

        layout.addWidget(self._back_btn, 0, Qt.AlignmentFlag.AlignTop)

        # Title and Subtitle
        title_box = QVBoxLayout()
        title_box.setSpacing(4)

        self._title_lbl = QLabel(self._title)
        self._title_lbl.setObjectName("page_title")
        title_box.addWidget(self._title_lbl)

        if self._subtitle:
            self._subtitle_lbl = QLabel(self._subtitle)
            self._subtitle_lbl.setObjectName("page_subtitle")
            self._subtitle_lbl.setWordWrap(True)
            self._subtitle_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            title_box.addWidget(self._subtitle_lbl)

        layout.addLayout(title_box, 1)

    def _apply_theme(self, is_dark: bool) -> None:
        from ui.icons import get_icon
        from ui.theme import ThemeManager
        tm = ThemeManager.instance()

        self._back_btn.setIcon(get_icon("arrow_left", color=tm.color("text_sub"), size=18))
        self.setStyleSheet(f"""
            QPushButton#back_btn {{
                background: transparent;
                border: 1px solid transparent;
                border-radius: 8px;
                color: {tm.color('text_sub')};
                padding: 0;
            }}
            QPushButton#back_btn:hover {{
                background: {tm.color('surface_hover')};
                color: {tm.color('text_main')};
            }}
            QPushButton#back_btn:pressed {{
                background: {tm.color('surface_pressed')};
                color: {tm.color('text_main')};
            }}
            QPushButton#back_btn:focus {{
                border: 2px solid {tm.color('focus_ring')};
            }}
            QLabel#page_title {{
                font-size: 22px;
                font-weight: 700;
                letter-spacing: -0.4px;
                color: {tm.color('text_main')};
            }}
            QLabel#page_subtitle {{
                font-size: 13px;
                font-weight: 400;
                color: {tm.color('text_sub')};
            }}
        """)

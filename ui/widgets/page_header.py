"""
ui/widgets/page_header.py — Standardized page and section headers for the Notch design system.
Provides unified typography, optional back navigation, and right-aligned action slots.
"""

from __future__ import annotations

from typing import Optional
from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from ui.icons import get_icon
from ui.theme import ThemeManager, PAGE_MARGIN_H, PAGE_MARGIN_V


class PageHeader(QWidget):
    """Consistent top-of-page header with title, subtitle, optional back action, and action strip."""

    back_requested = Signal()

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        back_enabled: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page_header")
        self._back_enabled = back_enabled

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        self._back_btn = QPushButton()
        self._back_btn.setObjectName("page_header_back_btn")
        self._back_btn.setProperty("variant", "ghost")
        self._back_btn.setProperty("mouse_focus_clears", True)
        self._back_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.setFixedSize(34, 34)
        self._back_btn.setIconSize(QSize(18, 18))
        self._back_btn.setToolTip("Go back")
        self._back_btn.setAccessibleName("Go back")
        self._back_btn.clicked.connect(self.back_requested.emit)
        self._back_btn.setVisible(back_enabled)
        root.addWidget(self._back_btn, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("page_title")
        self.title_label.setProperty("role", "page_title")
        text_col.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("page_subtitle")
        self.subtitle_label.setProperty("role", "page_subtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.subtitle_label.setVisible(bool(subtitle))
        text_col.addWidget(self.subtitle_label)

        root.addLayout(text_col, 1)

        self._actions_layout = QHBoxLayout()
        self._actions_layout.setContentsMargins(0, 0, 0, 0)
        self._actions_layout.setSpacing(8)
        self._actions_layout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(self._actions_layout)

        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def _apply_theme(self, _is_dark: bool) -> None:
        tm = ThemeManager.instance()
        self._back_btn.setIcon(get_icon("arrow_left", color=tm.color("text_sub"), size=18))
        self.setStyleSheet(f"""
            QLabel#page_title {{
                font-size: 22px;
                font-weight: 700;
                color: {tm.color('text_main')};
                letter-spacing: -0.4px;
                background: transparent;
            }}
            QLabel#page_subtitle {{
                font-size: 13px;
                font-weight: 400;
                color: {tm.color('text_sub')};
                background: transparent;
            }}
            QPushButton#page_header_back_btn {{
                padding: 0px;
                border-radius: 8px;
            }}
        """)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)

    def set_subtitle(self, subtitle: str) -> None:
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))

    def set_back_visible(self, visible: bool) -> None:
        self._back_enabled = visible
        self._back_btn.setVisible(visible)

    def add_action(self, widget: QWidget) -> None:
        """Append a right-aligned action control (badge, filter, or button)."""
        self._actions_layout.addWidget(widget)


class SectionHeader(QWidget):
    """Consistent uppercase section eyebrow with optional count text and ghost action."""

    action_clicked = Signal()

    def __init__(
        self,
        title: str,
        count_text: str = "",
        action_text: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("section_header_widget")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("section_header")
        self.title_label.setProperty("role", "section_title")
        layout.addWidget(self.title_label)

        self.count_label = QLabel(count_text)
        self.count_label.setObjectName("section_count")
        self.count_label.setVisible(bool(count_text))
        layout.addWidget(self.count_label)

        layout.addStretch()

        self.action_btn = QPushButton(action_text)
        self.action_btn.setObjectName("section_action_btn")
        self.action_btn.setProperty("variant", "ghost")
        self.action_btn.setProperty("mouse_focus_clears", True)
        self.action_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_btn.clicked.connect(self.action_clicked.emit)
        self.action_btn.setVisible(bool(action_text))
        layout.addWidget(self.action_btn)

        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def _apply_theme(self, _is_dark: bool) -> None:
        tm = ThemeManager.instance()
        self.setStyleSheet(f"""
            QLabel#section_header {{
                font-size: 11px;
                font-weight: 700;
                color: {tm.color('text_muted')};
                letter-spacing: 1.1px;
                text-transform: uppercase;
                background: transparent;
            }}
            QLabel#section_count {{
                font-size: 11px;
                font-weight: 600;
                color: {tm.color('text_muted')};
                background: {tm.color('surface_secondary')};
                border-radius: 6px;
                padding: 1px 7px;
            }}
            QPushButton#section_action_btn {{
                font-size: 12px;
                font-weight: 600;
                padding: 4px 10px;
            }}
        """)

    def set_count_text(self, text: str) -> None:
        self.count_label.setText(text)
        self.count_label.setVisible(bool(text))


def create_page_scroll_area(
    margins: tuple[int, int, int, int] = (PAGE_MARGIN_H, PAGE_MARGIN_V, PAGE_MARGIN_H, PAGE_MARGIN_V),
    spacing: int = 20,
    parent: Optional[QWidget] = None,
) -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    """Create a borderless vertical page scroll area with standardized shell padding."""
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

    inner = QWidget()
    inner.setObjectName("page_scroll_content")
    inner.setStyleSheet("QWidget#page_scroll_content { background: transparent; }")
    layout = QVBoxLayout(inner)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)

    scroll.setWidget(inner)
    return scroll, inner, layout

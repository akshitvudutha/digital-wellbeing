"""
ui/widgets/empty_state.py — Unified, low-noise empty state widget for Notch views and cards.
"""

from __future__ import annotations

from typing import Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ui.icons import get_pixmap
from ui.theme import ThemeManager


class EmptyState(QFrame):
    """Consistent centered empty state with soft icon container, concise copy, and optional CTA."""

    action_clicked = Signal()

    def __init__(
        self,
        icon_name: str = "info",
        title: str = "No activity recorded yet",
        description: str = "",
        action_text: str = "",
        action_variant: str = "secondary",
        compact: bool = False,
        bordered: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("empty_state")
        self._icon_name = icon_name
        self._compact = compact
        self._bordered = bordered

        pad_v = 20 if compact else 32
        pad_h = 20 if compact else 28

        layout = QVBoxLayout(self)
        layout.setContentsMargins(pad_h, pad_v, pad_h, pad_v)
        layout.setSpacing(8 if compact else 10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_box_size = 36 if compact else 44
        self._icon_holder = QLabel(self)
        self._icon_holder.setObjectName("empty_icon_holder")
        self._icon_holder.setFixedSize(icon_box_size, icon_box_size)
        self._icon_holder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._icon_holder, 0, Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("empty_title")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setWordWrap(True)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout.addWidget(self.title_label)

        self.description_label = QLabel(description, self)
        self.description_label.setObjectName("empty_sub")
        self.description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.description_label.setWordWrap(True)
        self.description_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.description_label.setContentsMargins(0, 0, 0, 2)
        self.description_label.setVisible(bool(description))
        layout.addWidget(self.description_label)

        self.action_btn = QPushButton(action_text, self)
        self.action_btn.setObjectName("empty_action_btn")
        self.action_btn.setProperty("variant", action_variant)
        if action_variant == "primary":
            self.action_btn.setProperty("primary", True)
        self.action_btn.setProperty("mouse_focus_clears", True)
        self.action_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_btn.clicked.connect(self.action_clicked.emit)
        self.action_btn.setVisible(bool(action_text))
        if action_text:
            layout.addSpacing(2)
        layout.addWidget(self.action_btn, 0, Qt.AlignmentFlag.AlignCenter)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def _apply_theme(self, _is_dark: bool) -> None:
        tm = ThemeManager.instance()
        bg = tm.color("surface_subtle") if self._bordered else "transparent"
        border = f"1px solid {tm.color('border_subtle')}" if self._bordered else "none"
        icon_radius = 18 if self._compact else 22
        icon_px = 18 if self._compact else 20

        self.setStyleSheet(f"""
            QFrame#empty_state {{
                background-color: {bg};
                border: {border};
                border-radius: 12px;
            }}
            QLabel#empty_icon_holder {{
                background-color: {tm.color('surface_secondary')};
                border: 1px solid {tm.color('border_subtle')};
                border-radius: {icon_radius}px;
            }}
            QLabel#empty_title {{
                font-size: {'14px' if self._compact else '15px'};
                font-weight: 600;
                color: {tm.color('text_main')};
                background: transparent;
            }}
            QLabel#empty_sub {{
                font-size: 13px;
                font-weight: 400;
                color: {tm.color('text_sub')};
                background: transparent;
            }}
        """)

        if self._icon_name:
            pm = get_pixmap(self._icon_name, color=tm.color("text_muted"), size=icon_px)
            self._icon_holder.setPixmap(pm)
            self._icon_holder.setVisible(not pm.isNull())
        else:
            self._icon_holder.hide()

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)

    def set_description(self, description: str) -> None:
        self.description_label.setText(description)
        self.description_label.setVisible(bool(description))

    def set_icon(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self._apply_theme(ThemeManager.instance().is_dark)

    def set_action(self, text: str) -> None:
        self.action_btn.setText(text)
        self.action_btn.setVisible(bool(text))

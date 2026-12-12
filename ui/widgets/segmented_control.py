"""
ui/widgets/segmented_control.py — Reusable, accessible segmented control component.
Supports keyboard navigation (Arrow keys, Space, Enter, Home, End), accessible focus states,
and theme-aware styling.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple, Union
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor, QKeyEvent
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QPushButton, QSizePolicy, QWidget
)

from ui.theme import ThemeManager


class SegmentButton(QPushButton):
    """Internal button used inside SegmentedControl with keyboard forwarding."""

    def __init__(self, text: str, parent=None):
        # Qt treats a single "&" as a mnemonic marker and hides it, so
        # "Exams & Deadlines" would render as "Exams  Deadlines".
        super().__init__(text.replace("&", "&&"), parent)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)


class SegmentedControl(QFrame):
    """
    A segmented pill control allowing selection among multiple mutually exclusive options.
    Full keyboard navigation: Left/Right/Up/Down arrow keys, Home, End, Space, Enter.
    """

    selection_changed = Signal(object)  # Emits value
    index_changed = Signal(int)         # Emits index

    def __init__(
        self,
        segments: List[Union[str, Tuple[str, Any], Tuple[str, Any, str]]],
        default_index: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("segmented_control")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setProperty("mouse_focus_clears", True)

        self._segments_data: List[Tuple[str, Any, Optional[str]]] = []
        self._buttons: List[SegmentButton] = []
        self._current_index = 0

        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        self._button_group.idClicked.connect(self._on_button_id_clicked)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(3, 3, 3, 3)
        self._layout.setSpacing(2)

        self.set_segments(segments, default_index=default_index)

        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def set_segments(
        self,
        segments: List[Union[str, Tuple[str, Any], Tuple[str, Any, str]]],
        default_index: int = 0,
    ) -> None:
        """Populate the segmented control with new items."""
        # Clean existing buttons
        for btn in self._buttons:
            self._button_group.removeButton(btn)
            self._layout.removeWidget(btn)
            btn.deleteLater()
        self._buttons.clear()
        self._segments_data.clear()

        for idx, item in enumerate(segments):
            if isinstance(item, tuple):
                if len(item) == 2:
                    label, val = item
                    icon = None
                else:
                    label, val, icon = item[0], item[1], item[2]
            else:
                label = str(item)
                val = item
                icon = None

            self._segments_data.append((label, val, icon))

            btn = SegmentButton(label, self)
            btn.setObjectName("segment_btn")
            if icon:
                from ui.icons import get_icon
                btn.setIcon(get_icon(icon, size=16))

            self._buttons.append(btn)
            self._button_group.addButton(btn, idx)
            self._layout.addWidget(btn)

        if self._buttons:
            target_idx = max(0, min(default_index, len(self._buttons) - 1))
            self.set_current_index(target_idx, emit_signal=False)

        self._apply_theme(ThemeManager.instance().is_dark)

    def _on_button_id_clicked(self, idx: int) -> None:
        if idx != self._current_index:
            self._current_index = idx
            val = self._segments_data[idx][1]
            self.selection_changed.emit(val)
            self.index_changed.emit(idx)

    def current_index(self) -> int:
        return self._current_index

    def current_value(self) -> Any:
        if 0 <= self._current_index < len(self._segments_data):
            return self._segments_data[self._current_index][1]
        return None

    def current_text(self) -> str:
        if 0 <= self._current_index < len(self._segments_data):
            return self._segments_data[self._current_index][0]
        return ""

    def count(self) -> int:
        return len(self._buttons)

    def set_current_index(self, index: int, emit_signal: bool = True) -> None:
        if 0 <= index < len(self._buttons):
            self._current_index = index
            self._buttons[index].setChecked(True)
            if emit_signal:
                val = self._segments_data[index][1]
                self.selection_changed.emit(val)
                self.index_changed.emit(index)

    def set_current_value(self, value: Any, emit_signal: bool = True) -> bool:
        for idx, (_, val, _) in enumerate(self._segments_data):
            if val == value:
                self.set_current_index(idx, emit_signal=emit_signal)
                return True
        return False

    def _apply_theme(self, is_dark: bool) -> None:
        tm = ThemeManager.instance()

        bg_frame = tm.color("surface_subtle")
        border_frame = tm.color("border_subtle")
        active_bg = tm.color("surface_elevated") if is_dark else "#FFFFFF"
        active_border = tm.color("border") if is_dark else "rgba(15, 23, 42, 0.10)"
        active_text = tm.color("text_main")
        inactive_text = tm.color("text_sub")
        hover_bg = tm.color("surface_hover")
        focus_ring = tm.color("focus_ring")

        self.setStyleSheet(f"""
            QFrame#segmented_control {{
                background-color: {bg_frame};
                border: 1px solid {border_frame};
                border-radius: 8px;
            }}
            QFrame#segmented_control:focus {{
                border: 2px solid {focus_ring};
            }}
            QPushButton#segment_btn {{
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
                color: {inactive_text};
                padding: 5px 12px;
                font-size: 12.5px;
                font-weight: 500;
            }}
            QPushButton#segment_btn:hover {{
                background-color: {hover_bg};
                color: {tm.color('text_main')};
            }}
            QPushButton#segment_btn:checked {{
                background-color: {active_bg};
                border: 1px solid {active_border};
                color: {active_text};
                font-weight: 600;
            }}
            QPushButton#segment_btn:focus {{
                border: 2px solid {focus_ring};
            }}
        """)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        count = len(self._buttons)
        if count == 0:
            super().keyPressEvent(event)
            return

        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            new_idx = (self._current_index - 1) % count
            self.set_current_index(new_idx)
            event.accept()
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            new_idx = (self._current_index + 1) % count
            self.set_current_index(new_idx)
            event.accept()
        elif key == Qt.Key.Key_Home:
            self.set_current_index(0)
            event.accept()
        elif key == Qt.Key.Key_End:
            self.set_current_index(count - 1)
            event.accept()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            # Re-emit current selection
            val = self.current_value()
            self.selection_changed.emit(val)
            self.index_changed.emit(self._current_index)
            event.accept()
        else:
            super().keyPressEvent(event)


class GroupedNavBar(QWidget):
    """
    Two-tier navigation bar separating primary workflow destinations from
    secondary utility tabs (analytics, history, settings) while emitting one
    unified index/value stream and preventing clipping at 1024x720.
    """

    selection_changed = Signal(object)
    index_changed = Signal(int)

    def __init__(
        self,
        primary_segments: List[Union[str, Tuple[str, Any], Tuple[str, Any, str]]],
        secondary_segments: Optional[List[Union[str, Tuple[str, Any], Tuple[str, Any, str]]]] = None,
        default_value: Any = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("grouped_nav_bar")
        self._items: List[Tuple[str, Any, bool]] = []  # (label, value, is_secondary)
        self._secondary_buttons: List[QPushButton] = []
        self._current_value: Any = None
        self._is_wrapped: Optional[bool] = None

        self._root_layout = QGridLayout(self)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setHorizontalSpacing(12)
        self._root_layout.setVerticalSpacing(8)
        self._root_layout.setColumnStretch(1, 1)

        self.primary_control = SegmentedControl(primary_segments, default_index=0, parent=self)
        for seg in self.primary_control._segments_data:
            self._items.append((seg[0], seg[1], False))
        self.primary_control.selection_changed.connect(self._on_primary_selected)
        self._root_layout.addWidget(self.primary_control, 0, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._secondary_frame = QFrame(self)
        self._secondary_frame.setObjectName("secondary_nav_strip")
        sec_layout = QHBoxLayout(self._secondary_frame)
        sec_layout.setContentsMargins(3, 3, 3, 3)
        sec_layout.setSpacing(2)

        self._sec_group = QButtonGroup(self)
        self._sec_group.setExclusive(False)

        for idx, item in enumerate(secondary_segments or []):
            if isinstance(item, tuple):
                label, val = item[0], item[1]
                icon_name = item[2] if len(item) > 2 else None
            else:
                label, val, icon_name = str(item), item, None

            self._items.append((label, val, True))
            btn = SegmentButton(label, self._secondary_frame)
            btn.setObjectName("secondary_nav_btn")
            btn.setProperty("mouse_focus_clears", True)
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
            if icon_name:
                from ui.icons import get_icon
                btn.setIcon(get_icon(icon_name, size=14))
            btn.clicked.connect(lambda _checked=False, v=val: self.set_current_value(v))
            self._sec_group.addButton(btn, idx)
            self._secondary_buttons.append(btn)
            sec_layout.addWidget(btn)

        self._secondary_frame.setVisible(bool(self._secondary_buttons))
        self._root_layout.addWidget(self._secondary_frame, 0, 2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        initial_val = default_value if default_value is not None else (self._items[0][1] if self._items else None)
        if initial_val is not None:
            self.set_current_value(initial_val, emit_signal=False)

        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def _reflow_for_width(self, width: int) -> None:
        if not self._secondary_buttons:
            return
        needed = (
            self.primary_control.sizeHint().width()
            + self._secondary_frame.sizeHint().width()
            + 16
        )
        should_wrap = width > 0 and width < needed
        if should_wrap == self._is_wrapped:
            return
        self._is_wrapped = should_wrap
        self._root_layout.removeWidget(self._secondary_frame)
        if should_wrap:
            self._root_layout.addWidget(self._secondary_frame, 1, 0, 1, 3, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        else:
            self._root_layout.addWidget(self._secondary_frame, 0, 2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_for_width(event.size().width())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._reflow_for_width(self.width())

    def minimumSizeHint(self):
        prim_hint = self.primary_control.minimumSizeHint()
        sec_hint = self._secondary_frame.minimumSizeHint() if self._secondary_buttons else prim_hint
        w = max(prim_hint.width(), sec_hint.width())
        if self._is_wrapped:
            h = prim_hint.height() + sec_hint.height() + self._root_layout.verticalSpacing()
        else:
            h = max(prim_hint.height(), sec_hint.height())
        return prim_hint.__class__(w, h)

    def _on_primary_selected(self, val: Any) -> None:
        self._set_visual_selection(val)
        idx = self._index_for_value(val)
        self.selection_changed.emit(val)
        if idx >= 0:
            self.index_changed.emit(idx)

    def _index_for_value(self, value: Any) -> int:
        for i, (_lbl, val, _is_sec) in enumerate(self._items):
            if val == value:
                return i
        return -1

    def _set_visual_selection(self, value: Any) -> None:
        self._current_value = value
        in_primary = any((val == value and not is_sec) for _lbl, val, is_sec in self._items)
        self.primary_control._button_group.setExclusive(False)
        for i, btn in enumerate(self.primary_control._buttons):
            seg_val = self.primary_control._segments_data[i][1]
            btn.blockSignals(True)
            btn.setChecked(in_primary and seg_val == value)
            btn.blockSignals(False)
        self.primary_control._button_group.setExclusive(True)

        sec_offset = sum(1 for _lbl, _val, is_sec in self._items if not is_sec)
        for i, btn in enumerate(self._secondary_buttons):
            item_val = self._items[sec_offset + i][1]
            btn.blockSignals(True)
            btn.setChecked(item_val == value)
            btn.blockSignals(False)

    def set_current_value(self, value: Any, emit_signal: bool = True) -> bool:
        idx = self._index_for_value(value)
        if idx < 0:
            return False

        is_secondary = self._items[idx][2]
        if not is_secondary:
            self.primary_control.set_current_value(value, emit_signal=False)
        self._set_visual_selection(value)
        if emit_signal:
            self.selection_changed.emit(value)
            self.index_changed.emit(idx)
        return True

    def set_current_index(self, index: int, emit_signal: bool = True) -> None:
        if 0 <= index < len(self._items):
            self.set_current_value(self._items[index][1], emit_signal=emit_signal)

    def current_value(self) -> Any:
        return self._current_value

    def current_index(self) -> int:
        return self._index_for_value(self._current_value)

    def _apply_theme(self, is_dark: bool) -> None:
        tm = ThemeManager.instance()
        sec_active_bg = tm.color("surface_elevated") if is_dark else "#FFFFFF"
        sec_active_border = tm.color("border") if is_dark else "rgba(15, 23, 42, 0.10)"

        self._secondary_frame.setStyleSheet(f"""
            QFrame#secondary_nav_strip {{
                background-color: transparent;
                border: 1px solid {tm.color('border_subtle')};
                border-radius: 8px;
            }}
            QPushButton#secondary_nav_btn {{
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
                color: {tm.color('text_muted')};
                padding: 5px 10px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton#secondary_nav_btn:hover {{
                background-color: {tm.color('surface_hover')};
                color: {tm.color('text_main')};
            }}
            QPushButton#secondary_nav_btn:checked {{
                background-color: {sec_active_bg};
                border: 1px solid {sec_active_border};
                color: {tm.color('accent')};
                font-weight: 600;
            }}
            QPushButton#secondary_nav_btn:focus {{
                border: 2px solid {tm.color('focus_ring')};
            }}
        """)

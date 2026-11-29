"""Persistent scientific calculator widget for engineering math, EDC, and chemistry."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from database.models import CalculatorHistoryEntry
from database.repository import Repository
from ui.theme import ThemeManager
from utils.math_engine import CalcError, CalcResult, evaluate_expression


class _CalculatorInput(QLineEdit):
    """QLineEdit supporting Enter/=, Esc, and Up/Down history recall."""

    evaluate_requested = Signal()
    clear_requested = Signal()
    history_up = Signal()
    history_down = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Equal):
            self.evaluate_requested.emit()
            return
        if key == Qt.Key.Key_Escape:
            self.clear_requested.emit()
            return
        if key == Qt.Key.Key_Up:
            self.history_up.emit()
            return
        if key == Qt.Key.Key_Down:
            self.history_down.emit()
            return
        super().keyPressEvent(event)


class ScientificCalculatorWidget(QFrame):
    """Non-eval scientific calculator with DEG/RAD, fraction toggle, Ans, and persistent SQLite history."""

    close_requested = Signal()
    insert_into_notes_requested = Signal(str)

    def __init__(
        self,
        repo: Optional[Repository] = None,
        subject_id: Optional[int] = None,
        show_close_button: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sw_calc_panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._repo = repo or Repository()
        self._subject_id = subject_id
        self._angle_mode = "DEG"
        self._fraction_mode = False
        self._last_ans = 0.0
        self._last_result: Optional[CalcResult] = None
        self._history_entries: list[CalculatorHistoryEntry] = []
        self._history_cursor = -1
        self._show_close = show_close_button

        self._build_ui()
        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)
        self.reload_history()

    def set_subject_id(self, subject_id: Optional[int]) -> None:
        self._subject_id = subject_id

    @property
    def angle_mode(self) -> str:
        return self._angle_mode

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 14)
        root.setSpacing(8)

        # Header row
        hdr = QHBoxLayout()
        title = QLabel("Scientific Calculator")
        title.setObjectName("calc_title")
        hdr.addWidget(title)
        hdr.addStretch()

        self._angle_btn = QPushButton("DEG")
        self._angle_btn.setObjectName("calc_mode_btn")
        self._angle_btn.setToolTip("Switch between Degrees and Radians")
        self._angle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._angle_btn.clicked.connect(self.toggle_angle_mode)
        hdr.addWidget(self._angle_btn)

        self._frac_btn = QPushButton("Dec")
        self._frac_btn.setObjectName("calc_mode_btn")
        self._frac_btn.setToolTip("Toggle Decimal / Fraction display")
        self._frac_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._frac_btn.clicked.connect(self.toggle_fraction_mode)
        hdr.addWidget(self._frac_btn)

        if self._show_close:
            close_btn = QPushButton("✕")
            close_btn.setObjectName("calc_mode_btn")
            close_btn.setFixedWidth(28)
            close_btn.setToolTip("Hide Calculator")
            close_btn.clicked.connect(self.close_requested.emit)
            hdr.addWidget(close_btn)
        root.addLayout(hdr)

        # Display box
        disp_card = QFrame()
        disp_card.setObjectName("calc_display")
        disp_layout = QVBoxLayout(disp_card)
        disp_layout.setContentsMargins(10, 8, 10, 8)
        disp_layout.setSpacing(4)

        self._input = _CalculatorInput()
        self._input.setObjectName("calc_expr_input")
        self._input.setPlaceholderText("Type expression e.g. sin(30) + sqrt(16) or 2*pi...")
        self._input.evaluate_requested.connect(self.evaluate_current)
        self._input.clear_requested.connect(self.clear_all)
        self._input.history_up.connect(lambda: self._step_history(1))
        self._input.history_down.connect(lambda: self._step_history(-1))
        disp_layout.addWidget(self._input)

        res_row = QHBoxLayout()
        self._ans_hint = QLabel("Ans = 0")
        self._ans_hint.setObjectName("calc_sub_lbl")
        res_row.addWidget(self._ans_hint)
        res_row.addStretch()

        self._result_lbl = QLabel("0")
        self._result_lbl.setObjectName("calc_result_lbl")
        self._result_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        res_row.addWidget(self._result_lbl)
        disp_layout.addLayout(res_row)
        root.addWidget(disp_card)

        # Quick utility actions
        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        copy_btn = QPushButton("Copy Result")
        copy_btn.setObjectName("calc_util_btn")
        copy_btn.clicked.connect(self.copy_result)
        clear_hist_btn = QPushButton("Clear History")
        clear_hist_btn.setObjectName("calc_util_btn")
        clear_hist_btn.clicked.connect(self.clear_history)
        act_row.addWidget(copy_btn)
        act_row.addWidget(clear_hist_btn)
        act_row.addStretch()
        root.addLayout(act_row)

        # Keypad Grid (5 columns x 8 rows)
        grid = QGridLayout()
        grid.setSpacing(5)
        buttons = [
            # row 0: trig & hyperbolic
            [("sin", "sin("), ("cos", "cos("), ("tan", "tan("), ("ln", "ln("), ("log", "log(")],
            # row 1: inverse trig & logs
            [("sin⁻¹", "asin("), ("cos⁻¹", "acos("), ("tan⁻¹", "atan("), ("eˣ", "exp("), ("10ˣ", "10^")],
            # row 2: hyperbolic & roots
            [("sinh", "sinh("), ("cosh", "cosh("), ("tanh", "tanh("), ("√", "sqrt("), ("xⁿ", "^")],
            # row 3: constants, factorial, mod, clear
            [("π", "pi"), ("e", "e"), ("n!", "!"), ("mod", " mod "), ("C", "__CLEAR__")],
            # row 4
            [("(", "("), (")", ")"), ("%", "%"), ("Ans", "Ans"), ("⌫", "__DEL__")],
            # row 5
            [("7", "7"), ("8", "8"), ("9", "9"), ("÷", "/"), ("x²", "^2")],
            # row 6
            [("4", "4"), ("5", "5"), ("6", "6"), ("×", "*"), ("1/x", "^(-1)")],
            # row 7
            [("1", "1"), ("2", "2"), ("3", "3"), ("−", "-"), ("+/-", "__NEG__")],
            # row 8
            [("0", "0"), (".", "."), ("00", "00"), ("+", "+"), ("=", "__EVAL__")],
        ]

        for r_idx, row_spec in enumerate(buttons):
            for c_idx, (label, token) in enumerate(row_spec):
                btn = QPushButton(label)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                if token == "__EVAL__":
                    btn.setObjectName("calc_eq_btn")
                elif token in ("__CLEAR__", "__DEL__"):
                    btn.setObjectName("calc_danger_btn")
                elif label in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "00"):
                    btn.setObjectName("calc_num_btn")
                else:
                    btn.setObjectName("calc_fn_btn")
                btn.setMinimumHeight(31)
                btn.clicked.connect(lambda _c=False, t=token: self._handle_token(t))
                grid.addWidget(btn, r_idx, c_idx)
        root.addLayout(grid)

        # Persistent history list
        hist_hdr = QLabel("History (click to reuse)")
        hist_hdr.setObjectName("calc_sub_lbl")
        root.addWidget(hist_hdr)

        self._history_list = QListWidget()
        self._history_list.setObjectName("calc_hist_list")
        self._history_list.setMaximumHeight(110)
        self._history_list.itemClicked.connect(self._on_history_item_clicked)
        root.addWidget(self._history_list)

    def toggle_angle_mode(self) -> None:
        self._angle_mode = "RAD" if self._angle_mode == "DEG" else "DEG"
        self._angle_btn.setText(self._angle_mode)
        if self._input.text().strip():
            self.evaluate_current(record_history=False)

    def toggle_fraction_mode(self) -> None:
        self._fraction_mode = not self._fraction_mode
        self._frac_btn.setText("Frac" if self._fraction_mode else "Dec")
        self._refresh_result_display()

    def _refresh_result_display(self) -> None:
        if self._last_result is None:
            return
        txt = self._last_result.fraction_text if self._fraction_mode else self._last_result.formatted
        self._result_lbl.setText(txt)

    def _handle_token(self, token: str) -> None:
        if token == "__EVAL__":
            self.evaluate_current()
        elif token == "__CLEAR__":
            self.clear_all()
        elif token == "__DEL__":
            self._input.backspace()
        elif token == "__NEG__":
            cur = self._input.text()
            if cur.startswith("-(") and cur.endswith(")"):
                self._input.setText(cur[2:-1])
            elif cur.startswith("-"):
                self._input.setText(cur[1:])
            elif cur:
                self._input.setText(f"-({cur})")
            else:
                self._input.insert("-")
        else:
            self._input.insert(token)

    def clear_all(self) -> None:
        self._input.clear()
        self._result_lbl.setText("0")
        self._last_result = None
        self._history_cursor = -1

    def evaluate_current(self, record_history: bool = True) -> Optional[CalcResult]:
        expr = self._input.text().strip()
        if not expr:
            return None
        try:
            res = evaluate_expression(expr, angle_mode=self._angle_mode, ans=self._last_ans)
            self._last_result = res
            self._last_ans = res.value
            self._ans_hint.setText(f"Ans = {res.formatted}")
            self._refresh_result_display()
            if record_history:
                entry = CalculatorHistoryEntry(
                    subject_id=self._subject_id,
                    expression=expr,
                    result_text=res.formatted,
                    angle_mode=self._angle_mode,
                    is_error=False,
                )
                self._repo.record_calculator_history(entry)
                self.reload_history()
            return res
        except CalcError as exc:
            self._result_lbl.setText(f"Error: {exc}")
            if record_history:
                self._repo.record_calculator_history(
                    CalculatorHistoryEntry(
                        subject_id=self._subject_id,
                        expression=expr,
                        result_text=str(exc),
                        angle_mode=self._angle_mode,
                        is_error=True,
                    )
                )
                self.reload_history()
            return None

    def copy_result(self) -> None:
        txt = self._result_lbl.text()
        if txt and not txt.startswith("Error:"):
            cb = QApplication.clipboard()
            if cb:
                cb.setText(txt)

    def reload_history(self) -> None:
        self._history_entries = self._repo.get_calculator_history(limit=30)
        self._history_list.clear()
        for entry in self._history_entries:
            prefix = f"[{entry.angle_mode}] "
            label = (
                f"{prefix}{entry.expression} = ! {entry.result_text}"
                if entry.is_error
                else f"{prefix}{entry.expression} = {entry.result_text}"
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry.expression)
            self._history_list.addItem(item)

    def clear_history(self) -> None:
        self._repo.clear_calculator_history()
        self.reload_history()

    def _on_history_item_clicked(self, item: QListWidgetItem) -> None:
        expr = item.data(Qt.ItemDataRole.UserRole)
        if expr:
            self._input.setText(str(expr))
            self._input.setFocus()

    def _step_history(self, delta: int) -> None:
        valid = [e for e in self._history_entries if not e.is_error]
        if not valid:
            return
        self._history_cursor = max(-1, min(len(valid) - 1, self._history_cursor + delta))
        if self._history_cursor == -1:
            self._input.clear()
        else:
            self._input.setText(valid[self._history_cursor].expression)

    def _apply_theme(self, _is_dark: bool) -> None:
        tm = ThemeManager.instance()
        self.setStyleSheet(f"""
            QFrame#sw_calc_panel {{
                background-color: {tm.color('surface_elevated')};
                border: 1px solid {tm.color('border_strong')};
                border-radius: 16px;
            }}
            QLabel#calc_title {{
                color: {tm.color('text_main')};
                font-size: 14px;
                font-weight: 800;
            }}
            QFrame#calc_display {{
                background-color: {tm.color('surface')};
                border: 1px solid {tm.color('border')};
                border-radius: 10px;
            }}
            QLineEdit#calc_expr_input {{
                background: transparent;
                border: none;
                color: {tm.color('text_main')};
                font-size: 14px;
                font-family: Consolas, monospace;
                padding: 2px;
            }}
            QLabel#calc_result_lbl {{
                color: {tm.color('accent')};
                font-size: 20px;
                font-weight: 800;
                font-family: Consolas, monospace;
            }}
            QLabel#calc_sub_lbl {{
                color: {tm.color('text_muted')};
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton#calc_mode_btn, QPushButton#calc_util_btn {{
                background-color: {tm.color('secondary_btn_bg')};
                color: {tm.color('text_main')};
                border: 1px solid {tm.color('border')};
                border-radius: 6px;
                padding: 3px 9px;
                font-size: 11px;
                font-weight: 700;
            }}
            QPushButton#calc_mode_btn:hover, QPushButton#calc_util_btn:hover {{
                background-color: {tm.color('secondary_btn_hover')};
            }}
            QPushButton#calc_num_btn {{
                background-color: {tm.color('card_bg')};
                color: {tm.color('text_main')};
                border: 1px solid {tm.color('border')};
                border-radius: 7px;
                font-size: 13px;
                font-weight: 700;
            }}
            QPushButton#calc_num_btn:hover {{
                background-color: {tm.color('surface_hover')};
            }}
            QPushButton#calc_fn_btn {{
                background-color: {tm.color('secondary_btn_bg')};
                color: {tm.color('text_sub')};
                border: 1px solid {tm.color('border')};
                border-radius: 7px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton#calc_fn_btn:hover {{
                color: {tm.color('text_main')};
                background-color: {tm.color('secondary_btn_hover')};
            }}
            QPushButton#calc_danger_btn {{
                background-color: {tm.color('danger_bg')};
                color: {tm.color('danger_text')};
                border: 1px solid {tm.color('danger_border')};
                border-radius: 7px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#calc_eq_btn {{
                background-color: {tm.color('accent')};
                color: #FFFFFF;
                border: none;
                border-radius: 7px;
                font-size: 15px;
                font-weight: 800;
            }}
            QPushButton#calc_eq_btn:hover {{
                background-color: {tm.color('accent_hover')};
            }}
            QListWidget#calc_hist_list {{
                background-color: {tm.color('surface')};
                border: 1px solid {tm.color('border')};
                border-radius: 8px;
                font-size: 11px;
                font-family: Consolas, monospace;
            }}
        """)

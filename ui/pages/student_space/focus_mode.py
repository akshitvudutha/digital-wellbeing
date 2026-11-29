"""
ui/pages/student_space/focus_mode.py — Focus Mode tab for Student Space 2.0.
Full Pomodoro/study session lifecycle with real countdown timer, presets, and controls.
"""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from database.repository import Repository
from protection.deep_work import DeepWorkController, DeepWorkPhase
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, section_title,
)
from ui.theme import ThemeManager
from utils.time_format import format_duration


STUDY_MODES = [
    ("study", "Study"),
    ("exam_prep", "Exam Preparation"),
    ("online_class", "Online Class"),
    ("revision", "Revision"),
    ("deep_work", "Deep Work"),
    ("reading", "Reading"),
]

PRESETS = [
    ("Pomodoro  25/5", 25, 5, 4),
    ("50-min Study  50/10", 50, 10, 2),
    ("Deep Work  90/15", 90, 15, 1),
]


def _fmt(seconds: int) -> str:
    m, s = divmod(max(0, seconds), 60)
    return f"{m:02d}:{s:02d}"


class FocusModeTab(QWidget):
    """Tab 2 — Focus Mode with Pomodoro engine, presets, and live countdown."""

    def __init__(
        self,
        repo: Repository,
        controller: DeepWorkController,
        navigate_to_focus_settings=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._controller = controller
        self._navigate_to_focus_settings = navigate_to_focus_settings
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._page, self._layout, _ = make_scroll_page(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._page)

        self._build_ui()

        ThemeManager.instance().theme_changed.connect(lambda _: apply_ss_style(self))
        apply_ss_style(self)

        self._controller.phase_changed.connect(self._on_phase_changed)
        self._controller.tick.connect(self._on_tick)
        self._controller.interval_changed.connect(self._on_interval_changed)
        self._controller.session_completed.connect(self._on_session_completed)
        self._controller.session_aborted.connect(self._on_session_aborted)
        self._controller.session_started.connect(lambda _: self._refresh_active_view())

        self.refresh()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        # Header
        header_layout = QVBoxLayout()
        title = QLabel("Focus Mode")
        title.setObjectName("page_title")
        sub = QLabel("Choose a preset or customise your work/break intervals, then start.")
        sub.setObjectName("page_subtitle")
        header_layout.addWidget(title)
        header_layout.addWidget(sub)
        self._layout.addLayout(header_layout)

        # Active Session Cockpit (shown only when active)
        self._cockpit = self._build_cockpit()
        self._layout.addWidget(self._cockpit)

        # Preset selector
        preset_card, preset_inner = make_card("ss_card")
        preset_inner.addWidget(section_title("Quick presets"))
        preset_btns = QHBoxLayout()
        preset_btns.setSpacing(10)
        for label, work, brk, intervals in PRESETS:
            btn = QPushButton(label)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.clicked.connect(lambda _, w=work, b=brk, i=intervals: self._apply_preset(w, b, i))
            preset_btns.addWidget(btn)
        preset_btns.addStretch()
        preset_inner.addLayout(preset_btns)
        self._layout.addWidget(preset_card)

        # Configuration card
        config_card, config_inner = make_card("ss_card")
        config_inner.addWidget(section_title("Session configuration"))

        config_grid = QGridLayout()
        config_grid.setHorizontalSpacing(16)
        config_grid.setVerticalSpacing(10)

        # Study mode
        self._mode_combo = QComboBox()
        for key, label in STUDY_MODES:
            self._mode_combo.addItem(label, key)
        config_grid.addWidget(QLabel("Session type"), 0, 0)
        config_grid.addWidget(self._mode_combo, 0, 1)

        # Subject
        subject_row = QHBoxLayout()
        self._subject_combo = QComboBox()
        self._subject_combo.setMinimumWidth(160)
        subject_row.addWidget(self._subject_combo, 1)
        config_grid.addWidget(QLabel("Subject"), 0, 2)
        config_grid.addLayout(subject_row, 0, 3)

        # Objective
        self._objective_edit = QLineEdit()
        self._objective_edit.setPlaceholderText("What will you focus on? (optional)")
        config_grid.addWidget(QLabel("Goal"), 1, 0)
        config_grid.addWidget(self._objective_edit, 1, 1, 1, 3)

        # Spinboxes
        self._work_minutes = self._spin(1, 180, 25, " min")
        self._break_minutes = self._spin(1, 60, 5, " min")
        self._intervals = self._spin(1, 10, 4, " intervals")
        config_grid.addWidget(QLabel("Work interval"), 2, 0)
        config_grid.addWidget(self._work_minutes, 2, 1)
        config_grid.addWidget(QLabel("Break"), 2, 2)
        config_grid.addWidget(self._break_minutes, 2, 3)
        config_grid.addWidget(QLabel("Intervals"), 3, 0)
        config_grid.addWidget(self._intervals, 3, 1)

        config_inner.addLayout(config_grid)

        # Total time display
        self._total_lbl = hint_label("")
        config_inner.addWidget(self._total_lbl)
        self._work_minutes.valueChanged.connect(self._update_total)
        self._break_minutes.valueChanged.connect(self._update_total)
        self._intervals.valueChanged.connect(self._update_total)
        self._update_total()

        # Start button
        self._start_btn = QPushButton("▶  Start Focus Session")
        self._start_btn.setObjectName("ss_primary")
        self._start_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._start_btn.clicked.connect(self._start_session)
        config_inner.addWidget(self._start_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        self._status_lbl = hint_label("")
        config_inner.addWidget(self._status_lbl)

        self._layout.addWidget(config_card)
        self._layout.addStretch()

    def _build_cockpit(self) -> QFrame:
        frame, layout = make_card("ss_card")

        # Phase badge + goal row
        top = QHBoxLayout()
        self._phase_badge = QLabel("WORKING")
        self._phase_badge.setObjectName("ss_phase_label")
        self._goal_lbl = QLabel("—")
        self._goal_lbl.setObjectName("ss_goal_label")
        top.addWidget(self._phase_badge)
        top.addWidget(self._goal_lbl, 1)

        # Big countdown
        countdown_row = QHBoxLayout()
        self._countdown = QLabel("00:00")
        self._countdown.setObjectName("ss_countdown")
        self._countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        countdown_row.addWidget(self._countdown)

        # Progress bar
        self._progress = QProgressBar()
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(8)

        # Interval info
        self._interval_lbl = QLabel("")
        self._interval_lbl.setObjectName("ss_interval_label")
        self._interval_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Controls
        controls = QHBoxLayout()
        controls.setSpacing(10)
        self._pause_btn = QPushButton("⏸  Pause")
        self._pause_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._pause_btn.clicked.connect(self._toggle_pause)

        self._finish_btn = QPushButton("✓  Finish Early")
        self._finish_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._finish_btn.clicked.connect(self._finish_early)

        self._cancel_btn = QPushButton("✕  Cancel")
        self._cancel_btn.setObjectName("ss_danger")
        self._cancel_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._cancel_btn.clicked.connect(self._cancel_session)

        controls.addWidget(self._pause_btn)
        controls.addWidget(self._finish_btn)
        controls.addWidget(self._cancel_btn)
        controls.addStretch()

        layout.addLayout(top)
        layout.addLayout(countdown_row)
        layout.addWidget(self._progress)
        layout.addWidget(self._interval_lbl)
        layout.addLayout(controls)

        frame.setVisible(False)
        return frame

    # ------------------------------------------------------------------
    @staticmethod
    def _spin(minimum: int, maximum: int, value: int, suffix: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setSuffix(suffix)
        return spin

    def _apply_preset(self, work: int, brk: int, intervals: int) -> None:
        self._work_minutes.setValue(work)
        self._break_minutes.setValue(brk)
        self._intervals.setValue(intervals)

    def _update_total(self) -> None:
        work_s = self._work_minutes.value() * self._intervals.value() * 60
        brk_s = self._break_minutes.value() * max(0, self._intervals.value() - 1) * 60
        self._total_lbl.setText(
            f"Total: {format_duration(work_s, compact=True)} work"
            f" + {format_duration(brk_s, compact=True)} breaks"
        )

    def _reload_subjects(self) -> None:
        selected = self._subject_combo.currentData()
        self._subject_combo.blockSignals(True)
        self._subject_combo.clear()
        self._subject_combo.addItem("No subject", None)
        for s in self._repo.get_study_subjects(active_only=True):
            self._subject_combo.addItem(s.name, s.id)
        idx = self._subject_combo.findData(selected)
        self._subject_combo.setCurrentIndex(max(0, idx))
        self._subject_combo.blockSignals(False)

    # ------------------------------------------------------------------
    # Controller event handlers
    # ------------------------------------------------------------------
    def _on_tick(self, remaining: int, total: int) -> None:
        if not self._controller.is_active:
            return
        self._progress.setMaximum(max(1, total))
        self._progress.setValue(max(0, total - remaining))
        self._countdown.setText(_fmt(remaining))

    def _on_phase_changed(self, phase_str: str) -> None:
        self._refresh_active_view()
        try:
            phase = DeepWorkPhase(phase_str)
        except ValueError:
            return
        if phase == DeepWorkPhase.SHORT_BREAK:
            self._phase_badge.setText("☕  BREAK")
        elif phase in (DeepWorkPhase.PAUSED_WORK, DeepWorkPhase.PAUSED_BREAK):
            self._phase_badge.setText("⏸  PAUSED")
        elif phase == DeepWorkPhase.WORK:
            self._phase_badge.setText("🎯  WORKING")
        elif phase in (DeepWorkPhase.IDLE, DeepWorkPhase.COMPLETED):
            self._refresh_active_view()

    def _on_interval_changed(self, current: int, total: int) -> None:
        self._interval_lbl.setText(f"Interval {current} of {total}")

    def _on_session_completed(self, session) -> None:
        self._refresh_active_view()
        self._status_lbl.setText(
            f"Session complete! {format_duration(session.actual_work_s, compact=True)} focused."
        )
        self.refresh()

    def _on_session_aborted(self) -> None:
        self._refresh_active_view()
        self._status_lbl.setText("Session cancelled.")
        self.refresh()

    # ------------------------------------------------------------------
    # Session control
    # ------------------------------------------------------------------
    def _start_session(self) -> None:
        if self._controller.is_active:
            self._status_lbl.setText("Finish or cancel the current session first.")
            return

        study_mode = str(self._mode_combo.currentData())
        self._controller.focus_manager.set_mode(study_mode)
        if not self._controller.focus_manager.ensure_mode_app_suggestions(study_mode):
            if self._navigate_to_focus_settings:
                self._navigate_to_focus_settings()
            self._status_lbl.setText(
                f"Add at least one allowed app in '{self._mode_combo.currentText()}' focus settings first."
            )
            return

        subject_id = self._subject_combo.currentData()
        subject_id = int(subject_id) if subject_id is not None else None
        goal = self._objective_edit.text().strip() or self._mode_combo.currentText()

        started = self._controller.start_session(
            goal=goal,
            work_minutes=self._work_minutes.value(),
            break_minutes=self._break_minutes.value(),
            total_intervals=self._intervals.value(),
            preset=f"{self._work_minutes.value()}/{self._break_minutes.value()}",
            mode=study_mode,
            subject_id=subject_id,
            study_mode=study_mode,
        )
        if not started:
            self._status_lbl.setText("Could not start session. Check subject availability.")
            return
        self._status_lbl.setText("")
        self._refresh_active_view()

    def _toggle_pause(self) -> None:
        if self._controller.is_paused:
            self._controller.resume_session()
            self._pause_btn.setText("⏸  Pause")
        else:
            self._controller.pause_session()
            self._pause_btn.setText("▶  Resume")

    def _finish_early(self) -> None:
        if self._controller.is_active:
            self._controller.finish_early()

    def _cancel_session(self) -> None:
        if not self._controller.is_active:
            return
        answer = QMessageBox.question(
            self, "Cancel session?",
            "The time already focused will be saved to your history.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._controller.cancel_session()

    # ------------------------------------------------------------------
    def _refresh_active_view(self) -> None:
        active = self._controller.is_active
        self._cockpit.setVisible(active)
        self._start_btn.setEnabled(not active)
        for w in (self._mode_combo, self._subject_combo, self._objective_edit,
                  self._work_minutes, self._break_minutes, self._intervals):
            w.setEnabled(not active)

        if active:
            subject = None
            if self._controller.subject_id:
                subject = self._repo.get_study_subject(self._controller.subject_id)
            self._goal_lbl.setText(
                self._controller.goal +
                (f" · {subject.name}" if subject else "")
            )
            paused = self._controller.is_paused
            self._pause_btn.setText("▶  Resume" if paused else "⏸  Pause")
            remaining = self._controller.remaining_seconds
            self._countdown.setText(_fmt(remaining))
            self._interval_lbl.setText(
                f"Interval {self._controller.current_interval} of {self._controller.total_intervals}"
            )

    def refresh(self) -> None:
        self._reload_subjects()
        self._refresh_active_view()

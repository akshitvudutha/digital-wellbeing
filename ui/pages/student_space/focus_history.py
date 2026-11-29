"""
ui/pages/student_space/focus_history.py — Focus History tab for Student Space 2.0.
Filterable, detailed log of all past study and deep work sessions.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from database.models import DeepWorkSession
from database.repository import Repository
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, section_title,
)
from ui.theme import ThemeManager
from utils.time_format import format_duration


class FocusHistoryTab(QWidget):
    """Tab 7 — Comprehensive filterable study session log."""

    def __init__(self, repo: Repository, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._page, self._layout, _ = make_scroll_page(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._page)

        self._build_ui()

        ThemeManager.instance().theme_changed.connect(lambda _: apply_ss_style(self))
        apply_ss_style(self)

        self.refresh()

    def _build_ui(self) -> None:
        header = QVBoxLayout()
        title = QLabel("Focus History")
        title.setObjectName("page_title")
        sub = QLabel("Detailed history and records of all completed and past study sessions.")
        sub.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(sub)
        self._layout.addLayout(header)

        # ── Filter Bar ────────────────────────────────────────────────
        filter_card, filter_inner = make_card("ss_card")
        f_row = QHBoxLayout()

        # Subject Filter
        f_row.addWidget(QLabel("Subject:"))
        self._filter_subject = QComboBox()
        self._filter_subject.addItem("All Subjects", None)
        self._filter_subject.currentIndexChanged.connect(lambda _: self._populate_list())
        f_row.addWidget(self._filter_subject)

        # Mode Filter
        f_row.addWidget(QLabel("Mode:"))
        self._filter_mode = QComboBox()
        self._filter_mode.addItem("All Modes", None)
        for key, name in (
            ("study", "Study"),
            ("exam_prep", "Exam Prep"),
            ("online_class", "Online Class"),
            ("revision", "Revision"),
            ("deep_work", "Deep Work"),
            ("reading", "Reading"),
        ):
            self._filter_mode.addItem(name, key)
        self._filter_mode.currentIndexChanged.connect(lambda _: self._populate_list())
        f_row.addWidget(self._filter_mode)

        # Status Filter
        f_row.addWidget(QLabel("Status:"))
        self._filter_status = QComboBox()
        self._filter_status.addItem("All Statuses", None)
        self._filter_status.addItem("Completed", "completed")
        self._filter_status.addItem("Finished Early", "finished_early")
        self._filter_status.addItem("Cancelled", "cancelled")
        self._filter_status.currentIndexChanged.connect(lambda _: self._populate_list())
        f_row.addWidget(self._filter_status)

        f_row.addStretch()
        filter_inner.addLayout(f_row)
        self._layout.addWidget(filter_card)

        # ── Sessions List Card ────────────────────────────────────────
        self._list_card, list_inner = make_card("ss_card")
        self._summary_lbl = hint_label("")
        list_inner.addWidget(self._summary_lbl)

        self._sessions_layout = QVBoxLayout()
        self._sessions_layout.setSpacing(10)
        list_inner.addLayout(self._sessions_layout)
        self._layout.addWidget(self._list_card)

        self._layout.addStretch()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._reload_subjects()
        self._populate_list()

    def _reload_subjects(self) -> None:
        curr = self._filter_subject.currentData()
        self._filter_subject.blockSignals(True)
        self._filter_subject.clear()
        self._filter_subject.addItem("All Subjects", None)
        for s in self._repo.get_study_subjects(active_only=False):
            self._filter_subject.addItem(s.name, s.id)
        idx = self._filter_subject.findData(curr)
        self._filter_subject.setCurrentIndex(max(0, idx))
        self._filter_subject.blockSignals(False)

    def _populate_list(self) -> None:
        clear_layout(self._sessions_layout)

        # Fetch historical sessions (e.g. past 180 days)
        today = date.today()
        start = today - timedelta(days=180)
        sessions = self._repo.get_student_study_sessions_for_range(start, today)

        # Apply in-memory filters
        sub_id = self._filter_subject.currentData()
        mode_val = self._filter_mode.currentData()
        status_val = self._filter_status.currentData()

        filtered = []
        for s in sessions:
            if sub_id is not None and s.subject_id != sub_id:
                continue
            if mode_val is not None and s.study_mode != mode_val:
                continue
            if status_val is not None and s.status != status_val:
                continue
            filtered.append(s)

        filtered.sort(key=lambda s: s.started_at, reverse=True)

        total_work = sum(s.actual_work_s for s in filtered)
        self._summary_lbl.setText(
            f"Showing {len(filtered)} sessions · {format_duration(total_work, compact=True)} total focused"
        )

        if not filtered:
            self._sessions_layout.addWidget(
                hint_label("No study sessions match your selected filter criteria.")
            )
            return

        subject_names = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}

        for sess in filtered:
            card = self._build_session_row(sess, subject_names)
            self._sessions_layout.addWidget(card)

    def _build_session_row(self, sess: DeepWorkSession, subjects: dict[int, str]) -> QFrame:
        frame = QFrame()
        frame.setObjectName("ss_inner_card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)

        # Top row: Goal, Subject, Status badge, Date
        top = QHBoxLayout()
        goal = sess.goal or "Focus Session"
        goal_lbl = QLabel(goal)
        goal_lbl.setObjectName("ss_section_title")
        top.addWidget(goal_lbl)

        sub_name = subjects.get(sess.subject_id)
        if sub_name:
            sub_badge = QLabel(sub_name)
            sub_badge.setObjectName("ss_accent_badge")
            top.addWidget(sub_badge)

        top.addStretch()

        # Status badge
        badge = QLabel(sess.status.replace("_", " ").upper())
        if sess.status == "completed":
            badge.setObjectName("ss_accent_badge")
        elif sess.status == "finished_early":
            badge.setObjectName("ss_warning_badge")
        else:
            badge.setObjectName("ss_danger_badge")
        top.addWidget(badge)

        # Date & Time
        dt_str = sess.started_at.strftime("%a %d %b, %H:%M")
        top.addWidget(hint_label(dt_str))
        layout.addLayout(top)

        # Details row: actual work vs target work, intervals, distractions
        details = QHBoxLayout()
        work_info = f"Focused: {format_duration(sess.actual_work_s, compact=True)} / {format_duration(sess.target_work_s, compact=True)}"
        intervals_info = f"Intervals: {sess.intervals_completed}/{sess.total_intervals}"
        mode_info = f"Mode: {sess.study_mode or 'study'}"

        distractions_count = 0
        try:
            entries = json.loads(sess.distractions_json or "[]")
            distractions_count = sum(int(e.get("count", 0)) for e in entries)
        except Exception:
            pass
        dist_info = f"Distractions blocked: {distractions_count}"

        details_lbl = hint_label(f"{work_info}  •  {intervals_info}  •  {mode_info}  •  {dist_info}")
        details.addWidget(details_lbl)
        details.addStretch()
        layout.addLayout(details)

        return frame

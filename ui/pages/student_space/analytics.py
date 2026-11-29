"""
ui/pages/student_space/analytics.py — Study Analytics tab for Student Space 2.0.
Calculates analytics strictly from real stored database sessions:
- Date range filters (7 days, 30 days, 90 days)
- Key metrics: total study time, completion rate, avg session length, total distractions blocked
- Subject distribution with breakdown bars
- Distraction leaderboard (most attempted blocked applications)
- Daily study distribution chart
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QProgressBar, QVBoxLayout, QWidget,
)

from database.repository import Repository
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, metric_label, section_title,
)
from ui.theme import ThemeManager
from utils.time_format import format_duration


class AnalyticsTab(QWidget):
    """Tab 6 — Rigorous study productivity analytics from real database sessions."""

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
        title = QLabel("Study Analytics")
        title.setObjectName("page_title")
        sub = QLabel("In-depth metrics and trends calculated from your verified study sessions.")
        sub.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(sub)
        self._layout.addLayout(header)

        # ── Range Filter Bar ──────────────────────────────────────────
        filter_card, filter_inner = make_card("ss_card")
        f_row = QHBoxLayout()
        f_lbl = QLabel("Time Period:")
        f_lbl.setObjectName("ss_section_title")
        self._range_combo = QComboBox()
        self._range_combo.addItem("Last 7 Days", 7)
        self._range_combo.addItem("Last 14 Days", 14)
        self._range_combo.addItem("Last 30 Days", 30)
        self._range_combo.addItem("Last 90 Days", 90)
        self._range_combo.currentIndexChanged.connect(lambda _: self.refresh())
        f_row.addWidget(f_lbl)
        f_row.addWidget(self._range_combo)
        f_row.addStretch()
        filter_inner.addLayout(f_row)
        self._layout.addWidget(filter_card)

        # ── KPI Metrics Grid ──────────────────────────────────────────
        kpi_card, kpi_inner = make_card("ss_card")
        kpi_inner.addWidget(section_title("Summary Overview"))
        self._kpi_grid = QGridLayout()
        self._kpi_grid.setSpacing(16)
        kpi_inner.addLayout(self._kpi_grid)
        self._layout.addWidget(kpi_card)

        # ── Daily Activity Bars ───────────────────────────────────────
        trend_card, trend_inner = make_card("ss_card")
        trend_inner.addWidget(section_title("Daily Focus Activity"))
        self._trend_layout = QVBoxLayout()
        self._trend_layout.setSpacing(6)
        trend_inner.addLayout(self._trend_layout)
        self._layout.addWidget(trend_card)

        # ── Subject Breakdown ─────────────────────────────────────────
        subj_card, subj_inner = make_card("ss_card")
        subj_inner.addWidget(section_title("Time by Subject"))
        self._subject_breakdown_layout = QVBoxLayout()
        self._subject_breakdown_layout.setSpacing(8)
        subj_inner.addLayout(self._subject_breakdown_layout)
        self._layout.addWidget(subj_card)

        # ── Distraction Analysis ──────────────────────────────────────
        dist_card, dist_inner = make_card("ss_card")
        dist_inner.addWidget(section_title("Distraction Analysis"))
        dist_inner.addWidget(
            hint_label("Applications blocked during work intervals when they attempted to launch or focus.")
        )
        self._distraction_layout = QVBoxLayout()
        self._distraction_layout.setSpacing(6)
        dist_inner.addLayout(self._distraction_layout)
        self._layout.addWidget(dist_card)

        self._layout.addStretch()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        days = int(self._range_combo.currentData() or 7)
        today = date.today()
        start_date = today - timedelta(days=days - 1)

        sessions = self._repo.get_student_study_sessions_for_range(start_date, today)

        self._render_kpis(sessions)
        self._render_trends(start_date, today, sessions)
        self._render_subjects(start_date, today, sessions)
        self._render_distractions(sessions)

    def _render_kpis(self, sessions) -> None:
        clear_layout(self._kpi_grid)

        total_work_s = sum(s.actual_work_s for s in sessions)
        total_sessions = len(sessions)
        completed = sum(s.status == "completed" for s in sessions)
        rate = f"{(completed / total_sessions * 100):.0f}%" if total_sessions else "0%"
        avg_s = (total_work_s / total_sessions) if total_sessions else 0

        distractions = 0
        for s in sessions:
            try:
                entries = json.loads(s.distractions_json or "[]")
                distractions += sum(int(e.get("count", 0)) for e in entries)
            except Exception:
                pass

        kpis = [
            (format_duration(total_work_s, compact=True), "total focus"),
            (str(total_sessions), "total sessions"),
            (rate, "completion rate"),
            (format_duration(avg_s, compact=True), "avg session length"),
            (str(distractions), "distractions blocked"),
        ]

        for col, (val, cap) in enumerate(kpis):
            w = metric_label(val, cap)
            self._kpi_grid.addWidget(w, 0, col)

    def _render_trends(self, start_date: date, end_date: date, sessions) -> None:
        clear_layout(self._trend_layout)

        daily_seconds: dict[date, float] = {}
        for s in sessions:
            d = s.started_at.date()
            daily_seconds[d] = daily_seconds.get(d, 0.0) + s.actual_work_s

        max_s = max(daily_seconds.values(), default=0.0)
        curr = start_date
        while curr <= end_date:
            row = QHBoxLayout()
            day_name = curr.strftime("%a %d %b")
            day_lbl = QLabel(day_name)
            day_lbl.setFixedWidth(85)

            s_val = daily_seconds.get(curr, 0.0)
            bar = QProgressBar()
            bar.setFixedHeight(8)
            bar.setTextVisible(False)
            bar.setMaximum(100)
            bar.setValue(int(s_val / max_s * 100) if max_s else 0)

            time_lbl = QLabel(format_duration(s_val, compact=True))
            time_lbl.setFixedWidth(70)
            time_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)

            row.addWidget(day_lbl)
            row.addWidget(bar, 1)
            row.addWidget(time_lbl)
            self._trend_layout.addLayout(row)

            curr += timedelta(days=1)

    def _render_subjects(self, start_date: date, end_date: date, sessions) -> None:
        clear_layout(self._subject_breakdown_layout)

        stats = self._repo.get_study_subject_stats(start_date, end_date, active_only=False)
        active_stats = [row for row in stats if row["actual_work_s"] > 0]
        active_stats.sort(key=lambda r: r["actual_work_s"], reverse=True)

        if not active_stats:
            self._subject_breakdown_layout.addWidget(
                hint_label("No study time recorded by subject in this period.")
            )
            return

        total_work_s = sum(r["actual_work_s"] for r in active_stats) or 1.0

        for row in active_stats:
            item = QVBoxLayout()
            item.setSpacing(4)
            top = QHBoxLayout()
            pct = int(row["actual_work_s"] / total_work_s * 100)

            top.addWidget(QLabel(row["name"]))
            top.addStretch()
            top.addWidget(hint_label(f"{format_duration(row['actual_work_s'], compact=True)} ({pct}%)"))
            item.addLayout(top)

            bar = QProgressBar()
            bar.setFixedHeight(6)
            bar.setTextVisible(False)
            bar.setValue(pct)
            item.addWidget(bar)

            self._subject_breakdown_layout.addLayout(item)

    def _render_distractions(self, sessions) -> None:
        clear_layout(self._distraction_layout)

        distractions: dict[str, int] = {}
        for s in sessions:
            try:
                entries = json.loads(s.distractions_json or "[]")
                for e in entries:
                    proc = str(e.get("process_name", "")).strip().lower()
                    if proc:
                        distractions[proc] = distractions.get(proc, 0) + int(e.get("count", 0))
            except Exception:
                pass

        if not distractions:
            self._distraction_layout.addWidget(
                hint_label("Zero distraction attempts recorded in this period! Clean focus.")
            )
            return

        top_blocked = sorted(distractions.items(), key=lambda x: x[1], reverse=True)[:8]
        max_count = top_blocked[0][1] if top_blocked else 1

        for proc_name, count in top_blocked:
            row = QHBoxLayout()
            name_lbl = QLabel(proc_name)
            name_lbl.setFixedWidth(140)

            bar = QProgressBar()
            bar.setFixedHeight(6)
            bar.setTextVisible(False)
            bar.setMaximum(100)
            bar.setValue(int(count / max_count * 100))

            count_lbl = QLabel(f"{count} blocked")
            count_lbl.setFixedWidth(80)
            count_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)

            row.addWidget(name_lbl)
            row.addWidget(bar, 1)
            row.addWidget(count_lbl)
            self._distraction_layout.addLayout(row)

"""
ui/pages/student_space/overview.py — Overview tab for Student Space 2.0.
Shows today's summary, quick stats, active session status, upcoming tasks, and streak.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from database.repository import Repository
from protection.deep_work import DeepWorkController, DeepWorkPhase
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, metric_label, section_title,
)
from ui.theme import ThemeManager
from utils.time_format import format_duration


class OverviewTab(QWidget):
    """Tab 1 — Today's summary, quick stats, streak, and upcoming tasks."""

    def __init__(
        self,
        repo: Repository,
        controller: DeepWorkController,
        navigate_to_focus=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._controller = controller
        self._navigate_to_focus = navigate_to_focus
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._page, self._layout, _ = make_scroll_page(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._page)

        self._build_ui()

        ThemeManager.instance().theme_changed.connect(lambda _: apply_ss_style(self))
        apply_ss_style(self)

        self._controller.phase_changed.connect(lambda _: self.refresh())
        self._controller.tick.connect(self._on_tick)
        self._controller.session_completed.connect(lambda _: self.refresh())

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        # ── Page header ──────────────────────────────────────────────
        header = QVBoxLayout()
        title = QLabel("Student Space")
        title.setObjectName("page_title")
        subtitle = QLabel("Your personal study command centre. Focus, plan, and grow.")
        subtitle.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(subtitle)
        self._layout.addLayout(header)

        # ── Active session banner (shown only while session active) ──
        self._active_banner = self._build_active_banner()
        self._layout.addWidget(self._active_banner)

        # ── Today quick stats ────────────────────────────────────────
        stats_card, stats_inner = make_card("ss_card")
        stats_inner.addWidget(section_title("Today"))
        self._stats_grid = QGridLayout()
        self._stats_grid.setSpacing(16)
        stats_inner.addLayout(self._stats_grid)
        self._layout.addWidget(stats_card)

        # ── Streak card ──────────────────────────────────────────────
        streak_card, streak_inner = make_card("ss_card")
        streak_row = QHBoxLayout()
        streak_inner.addLayout(streak_row)
        streak_inner.setSpacing(8)
        self._streak_number = QLabel("—")
        self._streak_number.setObjectName("ss_streak_number")
        streak_col = QVBoxLayout()
        streak_col.setSpacing(2)
        self._streak_title = QLabel("Day streak")
        self._streak_title.setObjectName("ss_section_title")
        self._streak_desc = hint_label("Study at least 1 session per day to build your streak.")
        streak_col.addWidget(self._streak_title)
        streak_col.addWidget(self._streak_desc)
        streak_col.addStretch()
        streak_row.addWidget(self._streak_number)
        streak_row.addSpacing(16)
        streak_row.addLayout(streak_col, 1)
        self._layout.addWidget(streak_card)

        # ── This week mini-heatmap ───────────────────────────────────
        week_card, week_inner = make_card("ss_card")
        week_inner.addWidget(section_title("This week"))
        self._week_summary_lbl = hint_label("")
        week_inner.addWidget(self._week_summary_lbl)
        self._heatmap_layout = QHBoxLayout()
        self._heatmap_layout.setSpacing(6)
        week_inner.addLayout(self._heatmap_layout)
        self._layout.addWidget(week_card)

        # ── Upcoming tasks ───────────────────────────────────────────
        tasks_card, tasks_inner = make_card("ss_card")
        tasks_row = QHBoxLayout()
        tasks_row.addWidget(section_title("Upcoming deadlines"))
        tasks_row.addStretch()
        self._layout.addWidget(tasks_card)
        self._tasks_inner = tasks_inner
        self._tasks_layout = QVBoxLayout()
        self._tasks_layout.setSpacing(8)
        tasks_inner.addLayout(self._tasks_layout)

        # ── Quick start button ───────────────────────────────────────
        quick_btn = QPushButton("▶  Start a focus session")
        quick_btn.setObjectName("ss_primary")
        quick_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        quick_btn.clicked.connect(lambda: self._navigate_to_focus("focus") if self._navigate_to_focus else None)
        self._layout.addWidget(quick_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        self._layout.addStretch()

    def _build_active_banner(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("ss_inner_card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        self._banner_phase = QLabel("WORKING")
        self._banner_phase.setObjectName("ss_phase_label")
        self._banner_goal = QLabel("—")
        self._banner_goal.setObjectName("ss_goal_label")
        self._banner_countdown = QLabel("—")
        self._banner_countdown.setObjectName("ss_countdown")
        self._banner_countdown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(self._banner_phase)
        top_row.addWidget(self._banner_goal, 1)
        top_row.addWidget(self._banner_countdown)
        layout.addLayout(top_row)

        self._banner_progress = QProgressBar()
        self._banner_progress.setTextVisible(False)
        self._banner_progress.setFixedHeight(5)
        layout.addWidget(self._banner_progress)

        self._banner_interval = hint_label("")
        layout.addWidget(self._banner_interval)

        btn_row = QHBoxLayout()
        self._banner_switch_btn = QPushButton("Go to Focus Mode →")
        self._banner_switch_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._banner_switch_btn.clicked.connect(
            lambda: self._navigate_to_focus("focus") if self._navigate_to_focus else None
        )
        btn_row.addWidget(self._banner_switch_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        frame.setVisible(False)
        return frame

    # ------------------------------------------------------------------
    def _on_tick(self, remaining: int, total: int) -> None:
        if not self._controller.is_active:
            return
        self._banner_progress.setMaximum(max(1, total))
        self._banner_progress.setValue(max(0, total - remaining))
        m, s = divmod(remaining, 60)
        self._banner_countdown.setText(f"{m:02d}:{s:02d}")

    def refresh(self) -> None:
        self._refresh_active_banner()
        self._refresh_stats()
        self._refresh_streak()
        self._refresh_week()
        self._refresh_tasks()

    def _refresh_active_banner(self) -> None:
        active = self._controller.is_active
        self._active_banner.setVisible(active)
        if active:
            phase = self._controller.phase.value.replace("_", " ").upper()
            self._banner_phase.setText(phase)
            goal = self._controller.goal
            subject = None
            if self._controller.subject_id:
                subject = self._repo.get_study_subject(self._controller.subject_id)
            self._banner_goal.setText(f"{goal}{' · ' + subject.name if subject else ''}")
            self._banner_interval.setText(
                f"Interval {self._controller.current_interval} / {self._controller.total_intervals}"
            )

    def _refresh_stats(self) -> None:
        clear_layout(self._stats_grid)
        today = date.today()
        sessions = self._repo.get_student_study_sessions_for_range(today, today)
        total_s = sum(s.actual_work_s for s in sessions)
        completed = sum(s.status == "completed" for s in sessions)
        distractions = 0
        for s in sessions:
            try:
                entries = json.loads(s.distractions_json or "[]")
                distractions += sum(int(e.get("count", 0)) for e in entries)
            except Exception:
                pass

        metrics = [
            (format_duration(total_s, compact=True), "focused today"),
            (str(len(sessions)), "sessions"),
            (str(completed), "completed"),
            (str(distractions), "distractions blocked"),
        ]
        for col, (val, cap) in enumerate(metrics):
            w = metric_label(val, cap)
            self._stats_grid.addWidget(w, 0, col)

    def _refresh_streak(self) -> None:
        # Compute streak: consecutive days with at least one completed/finished_early session
        streak = 0
        today = date.today()
        for offset in range(365):
            day = today - timedelta(days=offset)
            sessions = self._repo.get_student_study_sessions_for_range(day, day)
            if any(s.status in ("completed", "finished_early") for s in sessions):
                streak += 1
            else:
                break
        self._streak_number.setText(str(streak))
        if streak == 0:
            self._streak_desc.setText("No study sessions completed yet. Start your first!")
        elif streak == 1:
            self._streak_desc.setText("1-day streak — keep it going tomorrow!")
        else:
            self._streak_desc.setText(f"{streak} consecutive days with completed sessions. Outstanding!")

    def _refresh_week(self) -> None:
        clear_layout(self._heatmap_layout)
        today = date.today()
        week_start = today - timedelta(days=today.weekday())
        sessions = self._repo.get_student_study_sessions_for_range(week_start, today)
        total_week_s = sum(s.actual_work_s for s in sessions)
        completed_week = sum(s.status == "completed" for s in sessions)
        self._week_summary_lbl.setText(
            f"{format_duration(total_week_s, compact=True)} total · "
            f"{completed_week} of {len(sessions)} sessions completed"
        )

        daily: dict[date, float] = {}
        for s in sessions:
            d = s.started_at.date()
            daily[d] = daily.get(d, 0.0) + s.actual_work_s
        max_s = max(daily.values(), default=1.0)

        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        tm = ThemeManager.instance()
        accent = tm.color("accent")
        muted = tm.color("border")

        for offset in range(7):
            day = week_start + timedelta(days=offset)
            col = QVBoxLayout()
            col.setSpacing(4)
            col.setAlignment(Qt.AlignmentFlag.AlignBottom)

            secs = daily.get(day, 0.0)
            pct = int(secs / max_s * 100) if max_s else 0
            is_today = day == today

            bar_height = max(4, int(pct / 100 * 60))
            bar = QFrame()
            bar.setFixedSize(28, bar_height)
            color = accent if secs > 0 else muted
            border = "2px solid " + accent if is_today else "none"
            bar.setStyleSheet(
                f"background: {color}; border-radius: 4px; border: {border};"
            )
            bar.setToolTip(f"{day.strftime('%A')}: {format_duration(secs, compact=True)}")

            day_lbl = QLabel(day_names[offset])
            day_lbl.setObjectName("ss_heatmap_label")
            day_lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            col.addStretch()
            col.addWidget(bar, alignment=Qt.AlignmentFlag.AlignHCenter)
            col.addWidget(day_lbl, alignment=Qt.AlignmentFlag.AlignHCenter)
            self._heatmap_layout.addLayout(col)

        self._heatmap_layout.addStretch()

    def _refresh_tasks(self) -> None:
        clear_layout(self._tasks_layout)
        from datetime import datetime
        tasks = self._repo.get_study_planner_tasks()
        upcoming = [
            t for t in tasks
            if not t.is_completed and t.due_at >= datetime.now()
        ]
        upcoming.sort(key=lambda t: t.due_at)
        upcoming = upcoming[:5]

        if not upcoming:
            self._tasks_layout.addWidget(hint_label("No upcoming deadlines."))
            return

        subject_names = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}
        for task in upcoming:
            row = QHBoxLayout()
            due = task.due_at.strftime("%a, %d %b")
            days_left = (task.due_at.date() - date.today()).days
            badge_text = f"in {days_left}d" if days_left > 0 else "today"
            badge = QLabel(badge_text)
            badge.setObjectName("ss_accent_badge" if days_left > 2 else "ss_warning_badge" if days_left > 0 else "ss_danger_badge")
            subject = subject_names.get(task.subject_id, "")
            lbl = QLabel(f"{task.task_type.title()} · {task.title}{' · ' + subject if subject else ''} · {due}")
            lbl.setObjectName("ss_session_row")
            lbl.setWordWrap(True)
            row.addWidget(badge)
            row.addWidget(lbl, 1)
            self._tasks_layout.addLayout(row)

"""
ui/pages/student_space/daily_goals.py — Daily Goals tab for Student Space 2.0.
Track daily study targets, subject-by-subject daily quotas, and checklist for today.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from database.repository import Repository
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, metric_label, section_title,
)
from ui.theme import ThemeManager
from utils.time_format import format_duration


class DailyGoalsTab(QWidget):
    """Tab 5 — Daily Study Quotas & Checklist."""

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
        title = QLabel("Daily Goals & Quotas")
        title.setObjectName("page_title")
        sub = QLabel("Set daily study targets and complete your daily academic checklist.")
        sub.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(sub)
        self._layout.addLayout(header)

        # ── Primary Daily Target Card ─────────────────────────────────
        target_card, target_inner = make_card("ss_card")
        target_top = QHBoxLayout()
        target_top.addWidget(section_title("Today's Study Progress"))
        target_top.addStretch()
        set_goal_btn = QPushButton("Set Daily Target")
        set_goal_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        set_goal_btn.clicked.connect(self._set_daily_goal)
        target_top.addWidget(set_goal_btn)
        target_inner.addLayout(target_top)

        self._progress_metrics = QHBoxLayout()
        target_inner.addLayout(self._progress_metrics)

        self._daily_progress_bar = QProgressBar()
        self._daily_progress_bar.setFixedHeight(12)
        self._daily_progress_bar.setTextVisible(False)
        target_inner.addWidget(self._daily_progress_bar)

        self._congrats_lbl = QLabel("")
        self._congrats_lbl.setObjectName("ss_accent_badge")
        self._congrats_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._congrats_lbl.setVisible(False)
        target_inner.addWidget(self._congrats_lbl)

        self._layout.addWidget(target_card)

        # ── Subject Daily Quotas ──────────────────────────────────────
        subj_card, subj_inner = make_card("ss_card")
        subj_inner.addWidget(section_title("Subject Daily Quotas"))
        subj_inner.addWidget(hint_label("Progress toward each subject's daily study target."))

        self._subject_quotas_layout = QVBoxLayout()
        self._subject_quotas_layout.setSpacing(10)
        subj_inner.addLayout(self._subject_quotas_layout)
        self._layout.addWidget(subj_card)

        # ── Daily Checklist Card ──────────────────────────────────────
        todo_card, todo_inner = make_card("ss_card")
        todo_inner.addWidget(section_title("Today's Academic Checklist"))
        todo_inner.addWidget(hint_label("Timetable blocks and deadlines due today."))

        self._checklist_layout = QVBoxLayout()
        self._checklist_layout.setSpacing(8)
        todo_inner.addLayout(self._checklist_layout)
        self._layout.addWidget(todo_card)

        self._layout.addStretch()

    # ------------------------------------------------------------------
    def _get_target_minutes(self) -> int:
        stored = self._repo.get_setting("student_daily_target_minutes")
        if stored:
            try:
                return int(stored)
            except ValueError:
                pass
        # Default fallback: sum of subject daily targets or 120m
        subjects = self._repo.get_study_subjects(active_only=True)
        total = sum(s.daily_target_minutes for s in subjects)
        return total if total > 0 else 120

    def _set_daily_goal(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Set Daily Study Target")
        form = QFormLayout(dialog)
        spin = QSpinBox()
        spin.setRange(15, 1440)
        spin.setValue(self._get_target_minutes())
        spin.setSuffix(" min")
        form.addRow("Daily Study Goal:", spin)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dialog.accept)
        bb.rejected.connect(dialog.reject)
        form.addRow(bb)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._repo.set_setting("student_daily_target_minutes", str(spin.value()))
            self.refresh()

    def refresh(self) -> None:
        self._refresh_primary_progress()
        self._refresh_subject_quotas()
        self._refresh_checklist()

    def _refresh_primary_progress(self) -> None:
        clear_layout(self._progress_metrics)
        today = date.today()
        sessions = self._repo.get_student_study_sessions_for_range(today, today)
        actual_s = sum(s.actual_work_s for s in sessions)
        target_m = self._get_target_minutes()
        target_s = target_m * 60

        pct = min(100, int((actual_s / target_s * 100))) if target_s else 0
        self._daily_progress_bar.setValue(pct)

        m1 = metric_label(format_duration(actual_s, compact=True), "focused today")
        m2 = metric_label(format_duration(target_s, compact=True), "daily target")
        m3 = metric_label(f"{pct}%", "completed")

        self._progress_metrics.addWidget(m1)
        self._progress_metrics.addWidget(m2)
        self._progress_metrics.addWidget(m3)

        if actual_s >= target_s and target_s > 0:
            self._congrats_lbl.setText("🎉 Target Achieved! Fantastic dedication today!")
            self._congrats_lbl.setVisible(True)
        else:
            self._congrats_lbl.setVisible(False)

    def _refresh_subject_quotas(self) -> None:
        clear_layout(self._subject_quotas_layout)
        today = date.today()
        subjects = self._repo.get_study_subjects(active_only=True)
        if not subjects:
            self._subject_quotas_layout.addWidget(
                hint_label("No active subjects. Add subjects in the Study Planner to set individual quotas.")
            )
            return

        stats = {row["id"]: row for row in self._repo.get_study_subject_stats(today, today)}

        for subj in subjects:
            box = QVBoxLayout()
            box.setSpacing(4)
            metric = stats.get(subj.id, {})
            actual_s = float(metric.get("actual_work_s", 0.0))
            target_s = subj.daily_target_minutes * 60

            top_row = QHBoxLayout()
            name_lbl = QLabel(subj.name)
            name_lbl.setObjectName("ss_section_title")
            top_row.addWidget(name_lbl)
            top_row.addStretch()

            if target_s > 0:
                pct = min(100, int(actual_s / target_s * 100))
                stat_text = f"{format_duration(actual_s, compact=True)} / {format_duration(target_s, compact=True)} ({pct}%)"
            else:
                stat_text = f"{format_duration(actual_s, compact=True)} (no quota set)"

            top_row.addWidget(hint_label(stat_text))
            box.addLayout(top_row)

            if target_s > 0:
                bar = QProgressBar()
                bar.setFixedHeight(6)
                bar.setTextVisible(False)
                bar.setValue(pct)
                box.addWidget(bar)

            self._subject_quotas_layout.addLayout(box)

    def _refresh_checklist(self) -> None:
        clear_layout(self._checklist_layout)
        today = date.today()

        # Timetable items for today
        blocks = self._repo.get_study_blocks(on_date=today)
        today_blocks = [b for b in blocks if b.weekday == today.weekday()]

        # Tasks due today
        tasks = self._repo.get_study_planner_tasks()
        today_tasks = [t for t in tasks if t.due_at.date() == today]

        if not today_blocks and not today_tasks:
            self._checklist_layout.addWidget(
                hint_label("Nothing scheduled for today. Take a well-earned break or plan ahead in Study Planner!")
            )
            return

        for b in today_blocks:
            row = QHBoxLayout()
            cb = QCheckBox(f"Timetable: {b.start_time} · {b.name} ({b.work_minutes * b.intervals}m)")
            cb.setChecked(b.completed_for_date)
            cb.clicked.connect(lambda checked, bid=b.id: self._toggle_block(bid, checked))
            row.addWidget(cb)
            self._checklist_layout.addLayout(row)

        for t in today_tasks:
            row = QHBoxLayout()
            cb = QCheckBox(f"{t.task_type.title()}: {t.title} (due {t.due_at.strftime('%H:%M')})")
            cb.setChecked(t.is_completed)
            cb.clicked.connect(lambda checked, tid=t.id: self._toggle_task(tid, checked))
            row.addWidget(cb)
            self._checklist_layout.addLayout(row)

    def _toggle_block(self, block_id: int, completed: bool) -> None:
        self._repo.set_study_block_completed(block_id, date.today(), completed)
        self.refresh()

    def _toggle_task(self, task_id: int, completed: bool) -> None:
        self._repo.set_study_planner_task_completed(task_id, completed)
        self.refresh()

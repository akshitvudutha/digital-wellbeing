"""
ui/pages/student_space/study_planner.py — Study Planner tab for Student Space 2.0.
Subjects, recurring timetable blocks, assignments, exams, and chapter revision topics.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from PySide6.QtCore import QDate, QDateTime, QTime, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QSpinBox, QTimeEdit, QVBoxLayout, QWidget,
)

from database.models import StudyBlock, StudyExamTopic, StudyPlannerTask, StudySubject
from database.repository import Repository
from protection.deep_work import DeepWorkController
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, section_title,
)
from ui.theme import ThemeManager
from utils.time_format import format_duration


class StudyPlannerTab(QWidget):
    """Tab 4 — Complete academic study planner: timetable, tasks, exams, subjects."""

    def __init__(
        self,
        repo: Repository,
        controller: Optional[DeepWorkController] = None,
        on_start_block=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._controller = controller or DeepWorkController.instance(repo)
        self._on_start_block = on_start_block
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
        # Header
        header = QVBoxLayout()
        title = QLabel("Study Planner")
        title.setObjectName("page_title")
        sub = QLabel("Organise subjects, timetable recurring study blocks, and track deadlines.")
        sub.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(sub)
        self._layout.addLayout(header)

        # ── Subjects Section ──────────────────────────────────────────
        subj_card, subj_inner = make_card("ss_card")
        subj_title_row = QHBoxLayout()
        subj_title_row.addWidget(section_title("Academic Subjects"))
        subj_title_row.addStretch()
        add_subj_btn = QPushButton("+ Add Subject")
        add_subj_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_subj_btn.clicked.connect(self._add_subject)
        subj_title_row.addWidget(add_subj_btn)
        subj_inner.addLayout(subj_title_row)

        self._subjects_layout = QVBoxLayout()
        self._subjects_layout.setSpacing(6)
        subj_inner.addLayout(self._subjects_layout)
        self._layout.addWidget(subj_card)

        # ── Weekly Timetable Section ──────────────────────────────────
        tt_card, tt_inner = make_card("ss_card")
        tt_title_row = QHBoxLayout()
        tt_title_row.addWidget(section_title("Weekly Study Timetable"))
        tt_title_row.addStretch()
        add_block_btn = QPushButton("+ Add Study Block")
        add_block_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_block_btn.clicked.connect(lambda: self._edit_study_block())
        tt_title_row.addWidget(add_block_btn)
        tt_inner.addLayout(tt_title_row)

        self._timetable_layout = QVBoxLayout()
        self._timetable_layout.setSpacing(6)
        tt_inner.addLayout(self._timetable_layout)
        self._layout.addWidget(tt_card)

        # ── Deadlines & Exams Section ─────────────────────────────────
        task_card, task_inner = make_card("ss_card")
        task_title_row = QHBoxLayout()
        task_title_row.addWidget(section_title("Assignments, Exams & Revision"))
        task_title_row.addStretch()
        add_task_btn = QPushButton("+ Add Deadline")
        add_task_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_task_btn.clicked.connect(lambda: self._edit_planner_task())
        task_title_row.addWidget(add_task_btn)
        task_inner.addLayout(task_title_row)

        self._tasks_layout = QVBoxLayout()
        self._tasks_layout.setSpacing(6)
        task_inner.addLayout(self._tasks_layout)
        self._layout.addWidget(task_card)

        self._layout.addStretch()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._populate_subjects()
        self._populate_timetable()
        self._populate_tasks()

    # ------------------------------------------------------------------
    # Subject Management
    # ------------------------------------------------------------------
    def _populate_subjects(self) -> None:
        clear_layout(self._subjects_layout)
        subjects = self._repo.get_study_subjects(active_only=True)
        if not subjects:
            self._subjects_layout.addWidget(
                hint_label("No subjects added yet. Click '+ Add Subject' to get started.")
            )
            return

        today = date.today()
        stats = {row["id"]: row for row in self._repo.get_study_subject_stats(today, today)}

        for subj in subjects:
            row = QHBoxLayout()
            metric = stats.get(subj.id, {})
            actual_s = float(metric.get("actual_work_s", 0.0))
            target_s = subj.daily_target_minutes * 60

            name_lbl = QLabel(subj.name)
            name_lbl.setObjectName("ss_section_title")
            target_lbl = hint_label(
                f"{format_duration(actual_s, compact=True)} / {format_duration(target_s, compact=True)} today"
                if target_s else f"{format_duration(actual_s, compact=True)} today"
            )

            archive_btn = QPushButton("Archive")
            archive_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            archive_btn.clicked.connect(lambda _, s=subj.id: self._archive_subject(s))

            row.addWidget(name_lbl)
            row.addWidget(target_lbl, 1)
            row.addWidget(archive_btn)
            self._subjects_layout.addLayout(row)

    def _add_subject(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Academic Subject")
        form = QFormLayout(dialog)
        name_edit = QLineEdit()
        name_edit.setPlaceholderText("e.g. Mathematics, Biology, English")
        daily_target = QSpinBox()
        daily_target.setRange(0, 1440)
        daily_target.setValue(120)
        daily_target.setSuffix(" min")
        weekly_target = QSpinBox()
        weekly_target.setRange(0, 10080)
        weekly_target.setValue(600)
        weekly_target.setSuffix(" min")

        form.addRow("Subject name:", name_edit)
        form.addRow("Daily study target:", daily_target)
        form.addRow("Weekly study target:", weekly_target)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            name = name_edit.text().strip()
            if not name:
                return
            subject = StudySubject(
                name=name,
                daily_target_minutes=daily_target.value(),
                weekly_target_minutes=weekly_target.value(),
            )
            try:
                self._repo.save_study_subject(subject)
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Failed to save subject: {e}")
            self.refresh()

    def _archive_subject(self, subject_id: int) -> None:
        self._repo.set_study_subject_active(subject_id, False)
        self.refresh()

    # ------------------------------------------------------------------
    # Timetable Management
    # ------------------------------------------------------------------
    def _populate_timetable(self) -> None:
        clear_layout(self._timetable_layout)
        today = date.today()
        blocks = self._repo.get_study_blocks(on_date=today)
        if not blocks:
            self._timetable_layout.addWidget(
                hint_label("No timetable blocks set. Add recurring blocks for structured weekly routines.")
            )
            return

        subject_names = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}
        day_names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

        for weekday, day_name in enumerate(day_names):
            day_blocks = [b for b in blocks if b.weekday == weekday]
            if not day_blocks:
                continue

            day_header = QLabel(f"{day_name}{' (Today)' if weekday == today.weekday() else ''}")
            day_header.setObjectName("ss_section_title")
            self._timetable_layout.addWidget(day_header)

            for b in day_blocks:
                row = QHBoxLayout()
                work_s = b.work_minutes * b.intervals * 60
                subject = subject_names.get(b.subject_id, "No subject")
                desc = f"{b.start_time} · {b.name or 'Study'} · {subject} · {format_duration(work_s, compact=True)}"
                lbl = QLabel(desc)
                lbl.setObjectName("ss_session_row")
                lbl.setWordWrap(True)
                row.addWidget(lbl, 1)

                if weekday == today.weekday():
                    start_btn = QPushButton("▶ Start")
                    start_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                    start_btn.setEnabled(not b.completed_for_date)
                    start_btn.clicked.connect(lambda _, bid=b.id: self._trigger_start_block(bid))
                    row.addWidget(start_btn)

                    done_cb = QCheckBox("Done")
                    done_cb.setChecked(b.completed_for_date)
                    done_cb.clicked.connect(lambda checked, bid=b.id: self._toggle_block_done(bid, checked))
                    row.addWidget(done_cb)

                edit_btn = QPushButton("Edit")
                edit_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                edit_btn.clicked.connect(lambda _, bid=b.id: self._edit_study_block(bid))
                row.addWidget(edit_btn)

                del_btn = QPushButton("✕")
                del_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                del_btn.clicked.connect(lambda _, bid=b.id: self._delete_study_block(bid))
                row.addWidget(del_btn)

                self._timetable_layout.addLayout(row)

    def _trigger_start_block(self, block_id: int) -> None:
        if self._on_start_block:
            self._on_start_block(block_id)

    def _toggle_block_done(self, block_id: int, completed: bool) -> None:
        self._repo.set_study_block_completed(block_id, date.today(), completed)
        self.refresh()

    def _delete_study_block(self, block_id: int) -> None:
        self._repo.delete_study_block(block_id)
        self.refresh()

    def _edit_study_block(self, block_id: Optional[int] = None) -> None:
        block = next(
            (b for b in self._repo.get_study_blocks(enabled_only=False) if b.id == block_id),
            None,
        ) if block_id is not None else None

        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Study Block" if block else "Add Study Block")
        form = QFormLayout(dialog)

        name_edit = QLineEdit(block.name if block else "")
        weekday_combo = QComboBox()
        for idx, day in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")):
            weekday_combo.addItem(day, idx)
        weekday_combo.setCurrentIndex(block.weekday if block else date.today().weekday())

        time_edit = QTimeEdit()
        time_edit.setDisplayFormat("HH:mm")
        time_edit.setTime(QTime.fromString(block.start_time, "HH:mm") if block else QTime.currentTime())

        subject_combo = QComboBox()
        subject_combo.addItem("No subject", None)
        for s in self._repo.get_study_subjects():
            subject_combo.addItem(s.name, s.id)
        if block and block.subject_id:
            idx = subject_combo.findData(block.subject_id)
            if idx >= 0:
                subject_combo.setCurrentIndex(idx)

        work_spin = QSpinBox()
        work_spin.setRange(1, 180)
        work_spin.setValue(block.work_minutes if block else 25)
        work_spin.setSuffix(" min")

        break_spin = QSpinBox()
        break_spin.setRange(1, 30)
        break_spin.setValue(block.break_minutes if block else 5)
        break_spin.setSuffix(" min")

        intervals_spin = QSpinBox()
        intervals_spin.setRange(1, 8)
        intervals_spin.setValue(block.intervals if block else 1)

        form.addRow("Block Name:", name_edit)
        form.addRow("Day of Week:", weekday_combo)
        form.addRow("Start Time:", time_edit)
        form.addRow("Subject:", subject_combo)
        form.addRow("Work Interval:", work_spin)
        form.addRow("Break Interval:", break_spin)
        form.addRow("Intervals:", intervals_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            sub_id = subject_combo.currentData()
            new_block = StudyBlock(
                id=block.id if block else None,
                name=name_edit.text().strip() or (subject_combo.currentText() if sub_id else "Study"),
                weekday=int(weekday_combo.currentData()),
                start_time=time_edit.time().toString("HH:mm"),
                work_minutes=work_spin.value(),
                break_minutes=break_spin.value(),
                intervals=intervals_spin.value(),
                subject_id=int(sub_id) if sub_id is not None else None,
            )
            self._repo.save_study_block(new_block)
            self.refresh()

    # ------------------------------------------------------------------
    # Planner Tasks Management
    # ------------------------------------------------------------------
    def _populate_tasks(self) -> None:
        clear_layout(self._tasks_layout)
        tasks = self._repo.get_study_planner_tasks()
        if not tasks:
            self._tasks_layout.addWidget(
                hint_label("No deadlines or tasks planned. Add assignments, exams or revision goals.")
            )
            return

        subject_names = {s.id: s.name for s in self._repo.get_study_subjects(active_only=False)}

        for task in tasks[:15]:
            row = QHBoxLayout()
            done_cb = QCheckBox()
            done_cb.setChecked(task.is_completed)
            done_cb.clicked.connect(lambda checked, tid=task.id: self._toggle_task_done(tid, checked))
            row.addWidget(done_cb)

            subject = subject_names.get(task.subject_id, "")
            due_str = task.due_at.strftime("%a, %d %b · %H:%M")
            if not task.is_completed and task.due_at < datetime.now():
                due_str = f"OVERDUE · {due_str}"

            desc = f"{task.task_type.title()} · {task.title} · {due_str}{' · ' + subject if subject else ''}"
            lbl = QLabel(desc)
            lbl.setObjectName("ss_session_row")
            lbl.setWordWrap(True)
            row.addWidget(lbl, 1)

            if task.task_type == "exam":
                topics_btn = QPushButton("Topics")
                topics_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                topics_btn.clicked.connect(lambda _, tid=task.id: self._manage_exam_topics(tid))
                row.addWidget(topics_btn)

            edit_btn = QPushButton("Edit")
            edit_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            edit_btn.clicked.connect(lambda _, tid=task.id: self._edit_planner_task(tid))
            row.addWidget(edit_btn)

            del_btn = QPushButton("✕")
            del_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            del_btn.clicked.connect(lambda _, tid=task.id: self._delete_planner_task(tid))
            row.addWidget(del_btn)

            self._tasks_layout.addLayout(row)

    def _toggle_task_done(self, task_id: int, completed: bool) -> None:
        self._repo.set_study_planner_task_completed(task_id, completed)
        self.refresh()

    def _delete_planner_task(self, task_id: int) -> None:
        self._repo.delete_study_planner_task(task_id)
        self.refresh()

    def _edit_planner_task(self, task_id: Optional[int] = None) -> None:
        task = next(
            (t for t in self._repo.get_study_planner_tasks() if t.id == task_id),
            None,
        ) if task_id is not None else None

        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Deadline" if task else "Add Deadline / Exam")
        form = QFormLayout(dialog)

        title_edit = QLineEdit(task.title if task else "")
        type_combo = QComboBox()
        for key, name in (("assignment", "Assignment"), ("exam", "Exam"), ("revision", "Revision Task")):
            type_combo.addItem(name, key)
        if task:
            idx = type_combo.findData(task.task_type)
            if idx >= 0:
                type_combo.setCurrentIndex(idx)

        subj_combo = QComboBox()
        subj_combo.addItem("No subject", None)
        for s in self._repo.get_study_subjects():
            subj_combo.addItem(s.name, s.id)
        if task and task.subject_id:
            idx = subj_combo.findData(task.subject_id)
            if idx >= 0:
                subj_combo.setCurrentIndex(idx)

        due_edit = QDateTimeEdit()
        due_edit.setCalendarPopup(True)
        due_edit.setDisplayFormat("ddd, d MMM yyyy, HH:mm")
        due_edit.setDateTime(
            QDateTime(task.due_at.year, task.due_at.month, task.due_at.day, task.due_at.hour, task.due_at.minute)
            if task else QDateTime.currentDateTime().addDays(1)
        )

        reminder_cb = QCheckBox("Remind me before due date")
        reminder_cb.setChecked(bool(task and task.reminder_at))

        notes_edit = QLineEdit(task.notes if task else "")

        form.addRow("Title:", title_edit)
        form.addRow("Type:", type_combo)
        form.addRow("Subject:", subj_combo)
        form.addRow("Due Date:", due_edit)
        form.addRow("", reminder_cb)
        form.addRow("Notes:", notes_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            title = title_edit.text().strip()
            if not title:
                return
            sub_id = subj_combo.currentData()
            due_dt = due_edit.dateTime().toPython()
            rem_dt = due_dt - timedelta(hours=1) if reminder_cb.isChecked() else None

            new_task = StudyPlannerTask(
                id=task.id if task else None,
                title=title,
                task_type=str(type_combo.currentData()),
                due_at=due_dt,
                subject_id=int(sub_id) if sub_id is not None else None,
                reminder_at=rem_dt,
                notes=notes_edit.text().strip(),
            )
            self._repo.save_study_planner_task(new_task)
            self.refresh()

    def _manage_exam_topics(self, exam_task_id: int) -> None:
        exam = next(
            (t for t in self._repo.get_study_planner_tasks() if t.id == exam_task_id),
            None,
        )
        if not exam:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(f"Exam Revision Topics — {exam.title}")
        dialog.setMinimumWidth(560)
        vbox = QVBoxLayout(dialog)

        topics_layout = QVBoxLayout()
        vbox.addLayout(topics_layout)

        def reload_topics():
            clear_layout(topics_layout)
            topics = self._repo.get_study_exam_topics(exam_task_id)
            if not topics:
                topics_layout.addWidget(hint_label("No revision topics added yet."))
                return
            for topic in topics:
                row = QHBoxLayout()
                lbl = QLabel(f"• {topic.title} ({topic.status.replace('_', ' ')})")
                lbl.setObjectName("ss_session_row")
                row.addWidget(lbl, 1)

                del_btn = QPushButton("✕")
                del_btn.clicked.connect(lambda _, tid=topic.id: delete_topic(tid))
                row.addWidget(del_btn)
                topics_layout.addLayout(row)

        def add_topic():
            title, ok = QLineEdit(), True
            dlg = QDialog(dialog)
            dlg.setWindowTitle("Add Revision Topic")
            f = QFormLayout(dlg)
            t_edit = QLineEdit()
            f.addRow("Topic or Chapter:", t_edit)
            bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            bb.accepted.connect(dlg.accept)
            bb.rejected.connect(dlg.reject)
            f.addRow(bb)
            if dlg.exec() == QDialog.DialogCode.Accepted and t_edit.text().strip():
                new_topic = StudyExamTopic(
                    exam_task_id=exam_task_id,
                    title=t_edit.text().strip(),
                    status="not_started",
                    revision_target_minutes=30,
                )
                self._repo.save_study_exam_topic(new_topic)
                reload_topics()

        def delete_topic(topic_id: int):
            self._repo.delete_study_exam_topic(topic_id)
            reload_topics()

        add_btn = QPushButton("+ Add Topic or Chapter")
        add_btn.clicked.connect(add_topic)
        vbox.addWidget(add_btn)

        close_bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_bb.rejected.connect(dialog.reject)
        vbox.addWidget(close_bb)

        reload_topics()
        dialog.exec()

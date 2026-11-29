"""
ui/pages/student_space/student_settings.py — Settings tab for Student Space 2.0.
Preferences, defaults, notification options, and student profile customizations.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from database.repository import Repository
from ui.pages.student_space._base import (
    apply_ss_style, hint_label, make_card,
    make_scroll_page, section_title,
)
from ui.theme import ThemeManager


class StudentSettingsTab(QWidget):
    """Tab 8 — Student Space Preferences and Configuration."""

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
        title = QLabel("Student Space Settings")
        title.setObjectName("page_title")
        sub = QLabel("Customize default session parameters, strictness, and academic notification rules.")
        sub.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(sub)
        self._layout.addLayout(header)

        # ── Defaults Card ─────────────────────────────────────────────
        def_card, def_inner = make_card("ss_card")
        def_inner.addWidget(section_title("Default Session Configuration"))

        form = QFormLayout()
        form.setSpacing(12)

        self._default_mode_combo = QComboBox()
        for k, v in (
            ("study", "Study"),
            ("exam_prep", "Exam Preparation"),
            ("online_class", "Online Class"),
            ("revision", "Revision"),
            ("deep_work", "Deep Work"),
            ("reading", "Reading"),
        ):
            self._default_mode_combo.addItem(v, k)
        self._default_mode_combo.currentIndexChanged.connect(self._save_default_mode)
        form.addRow("Default Mode:", self._default_mode_combo)

        self._default_work_spin = QSpinBox()
        self._default_work_spin.setRange(5, 180)
        self._default_work_spin.setValue(25)
        self._default_work_spin.setSuffix(" min")
        self._default_work_spin.valueChanged.connect(self._save_default_work)
        form.addRow("Default Work Interval:", self._default_work_spin)

        self._default_break_spin = QSpinBox()
        self._default_break_spin.setRange(1, 60)
        self._default_break_spin.setValue(5)
        self._default_break_spin.setSuffix(" min")
        self._default_break_spin.valueChanged.connect(self._save_default_break)
        form.addRow("Default Break:", self._default_break_spin)

        def_inner.addLayout(form)
        self._layout.addWidget(def_card)

        # ── Behavior & Strictness ─────────────────────────────────────
        beh_card, beh_inner = make_card("ss_card")
        beh_inner.addWidget(section_title("Enforcement & Focus Behavior"))

        self._cb_strict = QCheckBox("Enable Strict Focus Mode by default (requires confirmation to abort early)")
        self._cb_strict.toggled.connect(self._save_strict)
        beh_inner.addWidget(self._cb_strict)

        self._cb_auto_break = QCheckBox("Automatically start break interval when work interval completes")
        self._cb_auto_break.toggled.connect(self._save_auto_break)
        beh_inner.addWidget(self._cb_auto_break)

        self._cb_notifications = QCheckBox("Play notification chime & show Windows toast when intervals transition")
        self._cb_notifications.toggled.connect(self._save_notifications)
        beh_inner.addWidget(self._cb_notifications)

        self._layout.addWidget(beh_card)

        # ── Data & Reset ──────────────────────────────────────────────
        data_card, data_inner = make_card("ss_card")
        data_inner.addWidget(section_title("Reset & Data Management"))
        data_inner.addWidget(
            hint_label(
                "Student data is stored 100% locally on your machine in the secure SQLite database. "
                "Archived subjects can be unarchived or permanently cleared."
            )
        )

        unarchive_btn = QPushButton("Restore Archived Subjects")
        unarchive_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        unarchive_btn.clicked.connect(self._restore_archived_subjects)

        reconfig_btn = QPushButton("Reconfigure Academic Stream & Subjects")
        reconfig_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        reconfig_btn.clicked.connect(self._reconfigure_academic_profile)

        btn_row = QHBoxLayout()
        btn_row.addWidget(reconfig_btn)
        btn_row.addWidget(unarchive_btn)
        btn_row.addStretch()
        data_inner.addLayout(btn_row)

        self._layout.addWidget(data_card)

        self._layout.addStretch()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        # Load saved settings
        mode = self._repo.get_setting("student_default_mode", "study")
        idx = self._default_mode_combo.findData(mode)
        if idx >= 0:
            self._default_mode_combo.setCurrentIndex(idx)

        work = self._repo.get_setting("student_default_work_min", "25")
        try:
            self._default_work_spin.setValue(int(work))
        except ValueError:
            pass

        brk = self._repo.get_setting("student_default_break_min", "5")
        try:
            self._default_break_spin.setValue(int(brk))
        except ValueError:
            pass

        self._cb_strict.setChecked(self._repo.get_setting("student_strict_default", "0") == "1")
        self._cb_auto_break.setChecked(self._repo.get_setting("student_auto_break", "1") == "1")
        self._cb_notifications.setChecked(self._repo.get_setting("student_notify_transitions", "1") == "1")

    def _save_default_mode(self) -> None:
        data = self._default_mode_combo.currentData()
        if data:
            self._repo.set_setting("student_default_mode", str(data))

    def _save_default_work(self) -> None:
        self._repo.set_setting("student_default_work_min", str(self._default_work_spin.value()))

    def _save_default_break(self) -> None:
        self._repo.set_setting("student_default_break_min", str(self._default_break_spin.value()))

    def _save_strict(self, checked: bool) -> None:
        self._repo.set_setting("student_strict_default", "1" if checked else "0")

    def _save_auto_break(self, checked: bool) -> None:
        self._repo.set_setting("student_auto_break", "1" if checked else "0")

    def _save_notifications(self, checked: bool) -> None:
        self._repo.set_setting("student_notify_transitions", "1" if checked else "0")

    def _restore_archived_subjects(self) -> None:
        archived = [s for s in self._repo.get_study_subjects(active_only=False) if not s.is_active]
        if not archived:
            QMessageBox.information(self, "No Archived Subjects", "There are no archived subjects to restore.")
            return

        for s in archived:
            self._repo.set_study_subject_active(s.id, True)

        QMessageBox.information(
            self,
            "Restored",
            f"Successfully restored {len(archived)} archived subject(s).",
        )

    def _reconfigure_academic_profile(self) -> None:
        try:
            from ui.widgets.student_onboarding_dialog import StudentOnboardingDialog
            dlg = StudentOnboardingDialog(repo=self._repo, parent=self.window())
            dlg.exec()
            self.refresh()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not launch profile setup: {e}")

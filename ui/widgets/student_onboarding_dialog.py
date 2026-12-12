"""
student_onboarding_dialog.py — First-run student setup wizard for Notch v4.0.
Guides students through identity, academic profile, subject setup, and daily goals.
100% offline, privacy-first, stored locally in SQLite.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional, List, Dict, Tuple

from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGraphicsOpacityEffect,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
    QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from database.models import StudySubject
from database.repository import Repository
from settings.manager import SettingsManager
from ui.theme import ThemeManager


DEFAULT_STREAM_SUBJECTS: Dict[str, List[Tuple[str, str, int]]] = {
    "mpc": [
        ("Mathematics", "#3B82F6", 60),
        ("Physics", "#8B5CF6", 60),
        ("Chemistry", "#10B981", 60),
        ("English", "#F59E0B", 30),
    ],
    "bipc": [
        ("Biology", "#10B981", 60),
        ("Physics", "#8B5CF6", 60),
        ("Chemistry", "#3B82F6", 60),
        ("English", "#F59E0B", 30),
    ],
    "commerce": [
        ("Accountancy", "#3B82F6", 60),
        ("Economics", "#10B981", 60),
        ("Business Studies", "#8B5CF6", 60),
        ("Mathematics", "#F59E0B", 45),
    ],
    "arts": [
        ("History", "#F59E0B", 60),
        ("Political Science", "#3B82F6", 60),
        ("Economics", "#10B981", 60),
        ("English", "#8B5CF6", 45),
    ],
    "btech_cse": [
        ("Data Structures & Algorithms", "#3B82F6", 60),
        ("Core CS (OS / DBMS / Networks)", "#8B5CF6", 60),
        ("Software Dev & Projects", "#EC4899", 60),
        ("Maths & Quantitative Aptitude", "#F59E0B", 45),
    ],
    "btech_ece": [
        ("Signals & Systems", "#3B82F6", 60),
        ("Digital Electronics / VLSI", "#8B5CF6", 60),
        ("Embedded Systems & Coding", "#10B981", 60),
        ("Engineering Mathematics", "#F59E0B", 45),
    ],
    "btech_other": [
        ("Core Engineering Subject 1", "#3B82F6", 60),
        ("Core Engineering Subject 2", "#8B5CF6", 60),
        ("Programming & Labs", "#10B981", 60),
        ("Mathematics & Analysis", "#F59E0B", 45),
    ],
    "general": [
        ("Primary Study Subject", "#3B82F6", 60),
        ("Secondary Study Subject", "#8B5CF6", 60),
        ("Practice & Revision", "#10B981", 45),
    ],
}


class StudentOnboardingDialog(QDialog):
    """Multi-step student onboarding wizard for Notch v4.0."""
    onboarding_completed = Signal(str)

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint,
        )
        self._repo = repo or Repository()
        self._sm = SettingsManager()
        self.setFixedSize(620, 520)
        self.setWindowTitle("Welcome to Notch")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._current_subjects: List[dict] = []
        self._step_index = 0

        # Smooth fade-in animation
        self._opacity_eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacity_eff)
        self._anim = QPropertyAnimation(self._opacity_eff, b"opacity")
        self._anim.setDuration(220)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._setup_ui()
        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def showEvent(self, event):
        super().showEvent(event)
        self._anim.start()
        if hasattr(self, "_name_input"):
            self._name_input.setFocus()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        self._bg_frame = QFrame()
        self._bg_frame.setObjectName("onboarding_card")
        card_layout = QVBoxLayout(self._bg_frame)
        card_layout.setContentsMargins(32, 28, 32, 24)
        card_layout.setSpacing(16)

        # Header bar with Step indicator and Brand
        top_bar = QHBoxLayout()
        logo_lbl = QLabel()
        logo_path = Path(__file__).parent.parent.parent / "assets" / "icons" / "app_logo.png"
        pix = QPixmap(str(logo_path))
        if not pix.isNull():
            logo_lbl.setPixmap(pix.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        top_bar.addWidget(logo_lbl)

        brand_lbl = QLabel("NOTCH")
        brand_lbl.setObjectName("onboarding_brand")
        top_bar.addWidget(brand_lbl)
        top_bar.addStretch()

        self._step_indicator = QLabel("Step 1 of 4")
        self._step_indicator.setObjectName("onboarding_step_indicator")
        top_bar.addWidget(self._step_indicator)
        card_layout.addLayout(top_bar)

        # Content Stack
        self._stack = QStackedWidget()

        # Step 0: Welcome & Identity
        self._step0_widget = self._build_step0()
        self._stack.addWidget(self._step0_widget)

        # Step 1: Academic Profile
        self._step1_widget = self._build_step1()
        self._stack.addWidget(self._step1_widget)

        # Step 2: Subject Setup
        self._step2_widget = self._build_step2()
        self._stack.addWidget(self._step2_widget)

        # Step 3: Goals & Rhythm
        self._step3_widget = self._build_step3()
        self._stack.addWidget(self._step3_widget)

        card_layout.addWidget(self._stack, 1)

        # Bottom Navigation Row
        nav_row = QHBoxLayout()
        nav_row.setSpacing(12)

        self._skip_btn = QPushButton("Not a student? Skip")
        self._skip_btn.setObjectName("onboarding_skip_btn")
        self._skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_btn.clicked.connect(self._on_skip)
        nav_row.addWidget(self._skip_btn)

        nav_row.addStretch()

        self._back_btn = QPushButton("Back")
        self._back_btn.setObjectName("onboarding_secondary_btn")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self._on_back)
        self._back_btn.hide()
        nav_row.addWidget(self._back_btn)

        self._next_btn = QPushButton("Continue")
        self._next_btn.setObjectName("onboarding_primary_btn")
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(self._on_next)
        nav_row.addWidget(self._next_btn)

        card_layout.addLayout(nav_row)
        main_layout.addWidget(self._bg_frame)

    # ------------------------------------------------------------------
    # Step Builders
    # ------------------------------------------------------------------
    def _build_step0(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(8, 12, 8, 12)
        l.setSpacing(16)
        l.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("Welcome to Notch")
        title.setObjectName("step_title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(title)

        sub = QLabel("Your personal study and digital wellbeing companion.\nLet's tailor Notch to your academic rhythm.")
        sub.setObjectName("step_subtitle")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        l.addWidget(sub)

        l.addSpacing(12)

        lbl_name = QLabel("What should we call you?")
        lbl_name.setObjectName("step_field_label")
        l.addWidget(lbl_name)

        self._name_input = QLineEdit()
        self._name_input.setObjectName("onboarding_input")
        self._name_input.setPlaceholderText("Enter your preferred name")
        self._name_input.setText(self._sm.display_name or "")
        self._name_input.returnPressed.connect(self._on_next)
        l.addWidget(self._name_input)

        l.addSpacing(12)

        # Privacy badge
        privacy_card = QFrame()
        privacy_card.setObjectName("onboarding_info_box")
        p_layout = QHBoxLayout(privacy_card)
        p_layout.setContentsMargins(12, 10, 12, 10)
        p_layout.setSpacing(10)

        p_icon = QLabel("🛡️")
        p_icon.setStyleSheet("font-size: 18px;")
        p_layout.addWidget(p_icon)

        p_text = QLabel("100% Local-First Storage. All usage & study data stays strictly on your PC. No accounts, zero cloud tracking, zero telemetry. (Optional secure check for software updates only).")
        p_text.setObjectName("info_box_text")
        p_text.setWordWrap(True)
        p_layout.addWidget(p_text, 1)

        l.addWidget(privacy_card)
        l.addStretch()
        return w

    def _build_step1(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(8, 8, 8, 8)
        l.setSpacing(14)

        title = QLabel("Choose Your Academic Profile")
        title.setObjectName("step_title")
        l.addWidget(title)

        sub = QLabel("Select your stream so Notch can configure relevant subjects and focus presets.")
        sub.setObjectName("step_subtitle")
        l.addWidget(sub)

        self._level_group = QButtonGroup(self)

        # Option A: Intermediate
        self._rb_intermediate = QRadioButton("Intermediate (Class 11 / 12)")
        self._rb_intermediate.setObjectName("profile_radio")
        self._rb_intermediate.setChecked(True)
        self._level_group.addButton(self._rb_intermediate, 0)
        l.addWidget(self._rb_intermediate)

        self._inter_stream_combo = QComboBox()
        self._inter_stream_combo.addItem("MPC (Mathematics, Physics, Chemistry)", "mpc")
        self._inter_stream_combo.addItem("BiPC (Biology, Physics, Chemistry)", "bipc")
        self._inter_stream_combo.addItem("Commerce (Accounts, Economics, Business)", "commerce")
        self._inter_stream_combo.addItem("Arts & Humanities", "arts")
        l.addWidget(self._inter_stream_combo)

        # Option B: B.Tech
        self._rb_btech = QRadioButton("B.Tech / Undergraduate Engineering")
        self._rb_btech.setObjectName("profile_radio")
        self._level_group.addButton(self._rb_btech, 1)
        l.addWidget(self._rb_btech)

        self._btech_branch_combo = QComboBox()
        self._btech_branch_combo.addItem("Computer Science & Engineering (CSE / IT)", "btech_cse")
        self._btech_branch_combo.addItem("Electronics & Communication (ECE / EEE)", "btech_ece")
        self._btech_branch_combo.addItem("Mechanical, Civil & Other Branches", "btech_other")
        l.addWidget(self._btech_branch_combo)

        # Option C: General
        self._rb_general = QRadioButton("Competitive Exam / Self-Study / General")
        self._rb_general.setObjectName("profile_radio")
        self._level_group.addButton(self._rb_general, 2)
        l.addWidget(self._rb_general)

        # Enable/disable combos based on selection
        def update_combos():
            self._inter_stream_combo.setEnabled(self._rb_intermediate.isChecked())
            self._btech_branch_combo.setEnabled(self._rb_btech.isChecked())

        self._rb_intermediate.toggled.connect(update_combos)
        self._rb_btech.toggled.connect(update_combos)
        self._rb_general.toggled.connect(update_combos)
        update_combos()

        l.addStretch()
        return w

    def _build_step2(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(8, 8, 8, 8)
        l.setSpacing(12)

        title = QLabel("Configure Your Study Subjects")
        title.setObjectName("step_title")
        l.addWidget(title)

        sub = QLabel("We've prepared starter subjects based on your stream. Adjust targets or add new ones.")
        sub.setObjectName("step_subtitle")
        l.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        self._subjects_inner = QWidget()
        self._subjects_inner.setStyleSheet("background: transparent;")
        self._subjects_layout = QVBoxLayout(self._subjects_inner)
        self._subjects_layout.setContentsMargins(0, 0, 0, 0)
        self._subjects_layout.setSpacing(8)
        scroll.setWidget(self._subjects_inner)
        l.addWidget(scroll, 1)

        # Add custom subject row
        add_row = QHBoxLayout()
        self._new_subject_edit = QLineEdit()
        self._new_subject_edit.setPlaceholderText("Add extra subject (e.g. Coding, Aptitude)")
        add_row.addWidget(self._new_subject_edit, 1)

        add_btn = QPushButton("+ Add")
        add_btn.setObjectName("onboarding_add_btn")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._add_custom_subject)
        add_row.addWidget(add_btn)
        l.addLayout(add_row)

        return w

    def _build_step3(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(8, 8, 8, 8)
        l.setSpacing(16)

        title = QLabel("Set Your Study Goals & Rhythm")
        title.setObjectName("step_title")
        l.addWidget(title)

        sub = QLabel("Establish consistent daily study targets and select your focus rhythm.")
        sub.setObjectName("step_subtitle")
        l.addWidget(sub)

        # Goal target row
        l.addWidget(QLabel("Daily Study Target:"))
        self._target_combo = QComboBox()
        self._target_combo.addItem("2 Hours per day (120 min)", 120)
        self._target_combo.addItem("3 Hours per day (180 min) — Recommended", 180)
        self._target_combo.addItem("4 Hours per day (240 min)", 240)
        self._target_combo.addItem("5 Hours per day (300 min) — Intense", 300)
        self._target_combo.setCurrentIndex(1)
        l.addWidget(self._target_combo)

        # Focus rhythm preset
        l.addWidget(QLabel("Preferred Focus Session Rhythm:"))
        self._preset_combo = QComboBox()
        self._preset_combo.addItem("25m Pomodoro (25 min study, 5 min break)", "pomodoro_25")
        self._preset_combo.addItem("50m Standard (50 min study, 10 min break)", "standard_50")
        self._preset_combo.addItem("90m Deep Work (90 min focus, 15 min break)", "deepwork_90")
        self._preset_combo.setCurrentIndex(0)
        l.addWidget(self._preset_combo)

        # Ready badge
        ready_card = QFrame()
        ready_card.setObjectName("onboarding_info_box")
        r_layout = QVBoxLayout(ready_card)
        r_layout.setContentsMargins(14, 12, 14, 12)
        r_layout.setSpacing(6)

        r_title = QLabel("✨ All Set for Success")
        r_title.setStyleSheet("font-weight: 700; font-size: 14px;")
        r_layout.addWidget(r_title)

        r_desc = QLabel("Find your timetable and study sessions in Student Space, and your notes and materials in Subjects. You can turn student tools off anytime in Settings.")
        r_desc.setObjectName("info_box_text")
        r_desc.setWordWrap(True)
        r_layout.addWidget(r_desc)
        l.addWidget(ready_card)

        l.addStretch()
        return w

    # ------------------------------------------------------------------
    # Dynamic Subjects Logic
    # ------------------------------------------------------------------
    def _load_stream_defaults(self) -> None:
        stream_key = "general"
        if self._rb_intermediate.isChecked():
            stream_key = self._inter_stream_combo.currentData() or "mpc"
        elif self._rb_btech.isChecked():
            stream_key = self._btech_branch_combo.currentData() or "btech_cse"

        raw = DEFAULT_STREAM_SUBJECTS.get(stream_key, DEFAULT_STREAM_SUBJECTS["general"])
        self._current_subjects = [
            {"name": name, "color": color, "target": target} for name, color, target in raw
        ]
        self._render_subjects_list()

    def _render_subjects_list(self) -> None:
        while self._subjects_layout.count():
            item = self._subjects_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for idx, subj in enumerate(self._current_subjects):
            row = QFrame()
            row.setObjectName("subject_setup_row")
            r_l = QHBoxLayout(row)
            r_l.setContentsMargins(12, 8, 12, 8)
            r_l.setSpacing(10)

            dot = QLabel("●")
            dot.setStyleSheet(f"color: {subj['color']}; font-size: 16px;")
            r_l.addWidget(dot)

            name_lbl = QLabel(subj["name"])
            name_lbl.setStyleSheet("font-weight: 600; font-size: 13px;")
            r_l.addWidget(name_lbl, 1)

            target_spin = QSpinBox()
            target_spin.setRange(15, 360)
            target_spin.setSingleStep(15)
            target_spin.setValue(subj["target"])
            target_spin.setSuffix(" min/day")
            target_spin.valueChanged.connect(lambda val, i=idx: self._update_subject_target(i, val))
            r_l.addWidget(target_spin)

            del_btn = QPushButton("✕")
            del_btn.setObjectName("onboarding_del_btn")
            del_btn.setFixedSize(24, 24)
            del_btn.clicked.connect(lambda _, i=idx: self._remove_subject(i))
            r_l.addWidget(del_btn)

            self._subjects_layout.addWidget(row)

    def _update_subject_target(self, idx: int, value: int) -> None:
        if 0 <= idx < len(self._current_subjects):
            self._current_subjects[idx]["target"] = value

    def _remove_subject(self, idx: int) -> None:
        if 0 <= idx < len(self._current_subjects):
            self._current_subjects.pop(idx)
            self._render_subjects_list()

    def _add_custom_subject(self) -> None:
        text = self._new_subject_edit.text().strip()
        if not text:
            return
        colors = ["#3B82F6", "#8B5CF6", "#10B981", "#EC4899", "#F59E0B"]
        color = colors[len(self._current_subjects) % len(colors)]
        self._current_subjects.append({"name": text, "color": color, "target": 60})
        self._new_subject_edit.clear()
        self._render_subjects_list()

    # ------------------------------------------------------------------
    # Step Navigation
    # ------------------------------------------------------------------
    def _on_next(self) -> None:
        if self._step_index == 0:
            name = self._name_input.text().strip()
            if name:
                self._sm.display_name = name

            self._step_index = 1
            self._stack.setCurrentIndex(1)
            self._step_indicator.setText("Step 2 of 4")
            self._back_btn.show()

        elif self._step_index == 1:
            self._load_stream_defaults()
            self._step_index = 2
            self._stack.setCurrentIndex(2)
            self._step_indicator.setText("Step 3 of 4")

        elif self._step_index == 2:
            self._step_index = 3
            self._stack.setCurrentIndex(3)
            self._step_indicator.setText("Step 4 of 4")
            self._next_btn.setText("Finish Setup")

        elif self._step_index == 3:
            self._on_finish()

    def _on_back(self) -> None:
        if self._step_index > 0:
            self._step_index -= 1
            self._stack.setCurrentIndex(self._step_index)
            self._step_indicator.setText(f"Step {self._step_index + 1} of 4")
            self._next_btn.setText("Continue")
            if self._step_index == 0:
                self._back_btn.hide()

    def _on_skip(self) -> None:
        self._sm.student_onboarding_completed = True
        self._sm.student_mode_enabled = False
        self._sm.name_prompt_completed = True
        self.onboarding_completed.emit(self._sm.display_name or "")
        self.reject()

    def _on_finish(self) -> None:
        # Save academic profile
        if self._rb_intermediate.isChecked():
            level = "intermediate"
            stream = self._inter_stream_combo.currentData()
        elif self._rb_btech.isChecked():
            level = "btech"
            stream = self._btech_branch_combo.currentData()
        else:
            level = "general"
            stream = "general"

        self._sm.academic_level = level
        self._sm.academic_stream = stream
        self._sm.daily_study_goal_minutes = int(self._target_combo.currentData() or 180)
        self._sm.preferred_focus_preset = str(self._preset_combo.currentData() or "pomodoro_25")
        self._sm.student_onboarding_completed = True
        self._sm.student_mode_enabled = True
        self._sm.name_prompt_completed = True

        # Seed subjects into database
        try:
            existing = {s.name.lower() for s in self._repo.get_study_subjects(active_only=False)}
            for subj in self._current_subjects:
                if subj["name"].lower() not in existing:
                    s_model = StudySubject(
                        name=subj["name"],
                        color=subj["color"],
                        daily_target_minutes=subj["target"],
                        weekly_target_minutes=subj["target"] * 5,
                        is_active=True,
                    )
                    self._repo.save_study_subject(s_model)
        except Exception:
            pass

        self.onboarding_completed.emit(self._sm.display_name)
        self.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._on_skip()
        else:
            super().keyPressEvent(event)

    def _apply_theme(self, is_dark: bool) -> None:
        tm = ThemeManager.instance()
        bg = "#11151C" if is_dark else "#FFFFFF"
        border = "rgba(255, 255, 255, 0.12)" if is_dark else "rgba(0, 0, 0, 0.12)"
        text_main = tm.color("text_main")
        text_sub = tm.color("text_sub")
        accent = tm.color("accent")
        surface = tm.color("surface")

        self.setStyleSheet(f"""
            QFrame#onboarding_card {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 14px;
            }}
            QLabel#onboarding_brand {{
                font-size: 15px;
                font-weight: 800;
                letter-spacing: 2px;
                color: {accent};
            }}
            QLabel#onboarding_step_indicator {{
                font-size: 12px;
                font-weight: 600;
                color: {text_sub};
            }}
            QLabel#step_title {{
                font-size: 20px;
                font-weight: 800;
                color: {text_main};
                letter-spacing: -0.3px;
            }}
            QLabel#step_subtitle {{
                font-size: 13px;
                color: {text_sub};
                line-height: 1.4;
            }}
            QLabel#step_field_label {{
                font-size: 13px;
                font-weight: 600;
                color: {text_main};
            }}
            QLineEdit#onboarding_input {{
                background: {surface};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 10px 14px;
                font-size: 14px;
                color: {text_main};
            }}
            QLineEdit#onboarding_input:focus {{
                border: 1px solid {accent};
            }}
            QFrame#onboarding_info_box {{
                background: {"rgba(59, 130, 246, 0.08)" if is_dark else "rgba(59, 130, 246, 0.06)"};
                border: 1px solid {"rgba(59, 130, 246, 0.2)" if is_dark else "rgba(59, 130, 246, 0.25)"};
                border-radius: 8px;
            }}
            QLabel#info_box_text {{
                font-size: 12px;
                color: {text_sub};
            }}
            QRadioButton#profile_radio {{
                font-size: 14px;
                font-weight: 600;
                color: {text_main};
                padding: 4px;
            }}
            QFrame#subject_setup_row {{
                background: {surface};
                border: 1px solid {border};
                border-radius: 8px;
            }}
            QPushButton#onboarding_add_btn {{
                background: {surface};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 600;
                color: {text_main};
            }}
            QPushButton#onboarding_del_btn {{
                background: transparent;
                border: none;
                color: {text_sub};
                font-weight: 700;
            }}
            QPushButton#onboarding_del_btn:hover {{
                color: #EF4444;
            }}
            QPushButton#onboarding_primary_btn {{
                background: {accent};
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                padding: 8px 20px;
                font-weight: 700;
                font-size: 13px;
            }}
            QPushButton#onboarding_secondary_btn {{
                background: {surface};
                border: 1px solid {border};
                color: {text_main};
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: 600;
                font-size: 13px;
            }}
            QPushButton#onboarding_skip_btn {{
                background: transparent;
                border: none;
                color: {text_sub};
                font-size: 12px;
                text-decoration: underline;
            }}
        """)

"""Shared theme styling and reusable UI helpers for the Student Study Workspace."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from ui.theme import ThemeManager


QUESTION_STATUS_META = {
    "not_started": ("Not Started", "neutral"),
    "practicing": ("Practicing", "info"),
    "completed": ("Completed", "success"),
    "needs_revision": ("Needs Revision", "warning"),
}

MISTAKE_STATUS_META = {
    "unreviewed": ("Unreviewed", "danger"),
    "needs_revision": ("Needs Revision", "warning"),
    "mastered": ("Mastered", "success"),
}


def make_status_pill(label: str, variant: str = "neutral") -> QLabel:
    pill = QLabel(label)
    pill.setObjectName(f"sw_pill_{variant}")
    pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return pill


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def make_card(object_name: str = "sw_card", parent=None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame(parent)
    card.setObjectName(object_name)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    return card, layout


def build_study_workspace_qss(tm: ThemeManager) -> str:
    return f"""
        QDialog#study_workspace_root {{
            background-color: {tm.color('bg')};
            color: {tm.color('text_main')};
        }}
        QDialog#study_workspace_root QLabel {{
            color: {tm.color('text_main')};
        }}
        QWidget#study_workspace_root, QWidget#sw_scroll_content, QScrollArea#sw_scroll {{
            background-color: {tm.color('bg')};
        }}
        QFrame#sw_topbar {{
            background-color: {tm.color('surface')};
            border-bottom: 1px solid {tm.color('border')};
        }}
        QFrame#sw_card {{
            background-color: {tm.color('card_bg')};
            border: 1px solid {tm.color('border')};
            border-radius: 14px;
        }}
        QFrame#sw_subject_card {{
            background-color: {tm.color('card_bg')};
            border: 1px solid {tm.color('border')};
            border-radius: 14px;
        }}
        QFrame#sw_subject_card:hover {{
            background-color: {tm.color('card_hover')};
            border: 1px solid {tm.color('border_hover')};
        }}
        QFrame#sw_inner_card {{
            background-color: {tm.color('surface')};
            border: 1px solid {tm.color('border')};
            border-radius: 10px;
        }}
        QFrame#sw_calc_panel {{
            background-color: {tm.color('surface_elevated')};
            border: 1px solid {tm.color('border_strong')};
            border-radius: 16px;
        }}
        QLabel#sw_title {{
            color: {tm.color('text_main')};
            font-size: 22px;
            font-weight: 800;
            letter-spacing: -0.4px;
        }}
        QLabel#sw_subtitle {{
            color: {tm.color('text_sub')};
            font-size: 13px;
        }}
        QLabel#sw_section_title {{
            color: {tm.color('text_main')};
            font-size: 15px;
            font-weight: 700;
        }}
        QLabel#sw_hint {{
            color: {tm.color('text_sub')};
            font-size: 12px;
        }}
        QLabel#sw_metric_val {{
            color: {tm.color('accent')};
            font-size: 22px;
            font-weight: 800;
        }}
        QLabel#sw_code_badge {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('accent')};
            border: 1px solid {tm.color('success_border')};
            border-radius: 6px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 700;
        }}
        QLabel#sw_pill_success {{
            background-color: {tm.color('success_bg')};
            color: {tm.color('success_text')};
            border: 1px solid {tm.color('success_border')};
            border-radius: 10px;
            padding: 2px 9px;
            font-size: 11px;
            font-weight: 700;
        }}
        QLabel#sw_pill_warning {{
            background-color: {tm.color('warning_bg')};
            color: {tm.color('warning_text')};
            border: 1px solid {tm.color('warning_border')};
            border-radius: 10px;
            padding: 2px 9px;
            font-size: 11px;
            font-weight: 700;
        }}
        QLabel#sw_pill_danger {{
            background-color: {tm.color('danger_bg')};
            color: {tm.color('danger_text')};
            border: 1px solid {tm.color('danger_border')};
            border-radius: 10px;
            padding: 2px 9px;
            font-size: 11px;
            font-weight: 700;
        }}
        QLabel#sw_pill_info {{
            background-color: {tm.color('info_bg')};
            color: {tm.color('info_text')};
            border: 1px solid {tm.color('info_border')};
            border-radius: 10px;
            padding: 2px 9px;
            font-size: 11px;
            font-weight: 700;
        }}
        QLabel#sw_pill_neutral {{
            background-color: {tm.color('surface_secondary')};
            color: {tm.color('text_sub')};
            border: 1px solid {tm.color('border')};
            border-radius: 10px;
            padding: 2px 9px;
            font-size: 11px;
            font-weight: 600;
        }}
        QPushButton#sw_primary_btn {{
            background-color: {tm.color('accent')};
            color: #FFFFFF;
            border: none;
            border-radius: 8px;
            padding: 8px 15px;
            font-size: 13px;
            font-weight: 700;
        }}
        QPushButton#sw_primary_btn:hover {{
            background-color: {tm.color('accent_hover')};
        }}
        QPushButton#sw_primary_btn:focus {{
            border: 2px solid {tm.color('focus_ring')};
        }}
        QPushButton#sw_secondary_btn {{
            background-color: {tm.color('secondary_btn_bg')};
            color: {tm.color('secondary_btn_text')};
            border: 1px solid {tm.color('secondary_btn_border')};
            border-radius: 8px;
            padding: 7px 12px;
            min-width: 0px;
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#sw_secondary_btn:hover {{
            background-color: {tm.color('secondary_btn_hover')};
        }}
        QPushButton#sw_danger_btn {{
            background-color: {tm.color('danger_bg')};
            color: {tm.color('danger_text')};
            border: 1px solid {tm.color('danger_border')};
            border-radius: 8px;
            padding: 6px 11px;
            min-width: 0px;
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#sw_danger_btn:hover {{
            background-color: {tm.color('danger_text')};
            color: #FFFFFF;
        }}
        QPushButton#sw_floating_calc_btn {{
            background-color: {tm.color('accent')};
            color: #FFFFFF;
            border: 1px solid {tm.color('success_border')};
            border-radius: 22px;
            padding: 10px 18px;
            font-size: 13px;
            font-weight: 700;
        }}
        QPushButton#sw_floating_calc_btn:hover {{
            background-color: {tm.color('accent_hover')};
        }}
        QPushButton#sw_subnav_btn {{
            background-color: {tm.color('surface')};
            color: {tm.color('text_sub')};
            border: 1px solid {tm.color('border')};
            border-radius: 8px;
            padding: 6px 12px;
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#sw_subnav_btn:hover {{
            background-color: {tm.color('surface_hover')};
            color: {tm.color('text_main')};
        }}
        QPushButton#sw_subnav_btn:checked,
        QPushButton#sw_subnav_btn[active="true"] {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('accent')};
            border: 1px solid {tm.color('success_border')};
            font-weight: 700;
        }}
        QPushButton#sw_tool_btn {{
            background-color: {tm.color('secondary_btn_bg')};
            color: {tm.color('secondary_btn_text')};
            border: 1px solid {tm.color('secondary_btn_border')};
            border-radius: 7px;
            padding: 5px 8px;
            min-width: 0px;
            font-size: 11.5px;
            font-weight: 600;
        }}
        QPushButton#sw_tool_btn:hover {{
            background-color: {tm.color('secondary_btn_hover')};
        }}
        QPushButton#sw_tool_btn:checked {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('accent')};
            border: 1px solid {tm.color('success_border')};
        }}
        QFrame#sw_music_bar {{
            background-color: {tm.color('surface_secondary')};
            border: 1px solid {tm.color('border')};
            border-radius: 17px;
        }}
        QToolButton#sw_music_main {{
            background: transparent;
            color: {tm.color('text_main')};
            border: none;
            border-radius: 13px;
            padding: 5px 8px;
            font-size: 12px;
            font-weight: 600;
        }}
        QToolButton#sw_music_main:hover {{
            background-color: {tm.color('surface_hover')};
        }}
        QListWidget#lib_nav {{
            background: transparent;
            border: none;
            padding: 0px;
            font-size: 13px;
        }}
        QListWidget#lib_nav::item {{
            padding: 8px 8px;
            border-radius: 8px;
            margin: 1px 0px;
        }}
        QListWidget#lib_nav::item:hover {{
            background-color: {tm.color('surface_hover')};
        }}
        QListWidget#lib_nav::item:selected {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('text_main')};
        }}
        QLineEdit#lib_title_edit {{
            background: transparent;
            border: 1px solid transparent;
            font-size: 17px;
            font-weight: 800;
            padding: 4px 4px;
        }}
        QLineEdit#lib_title_edit:hover {{
            border: 1px solid {tm.color('border')};
        }}
        QLineEdit#lib_title_edit:focus {{
            border: 1px solid {tm.color('accent')};
            background-color: {tm.color('input_bg')};
        }}
        QLabel#sw_question_title {{
            color: {tm.color('text_main')};
            font-size: 17px;
            font-weight: 800;
            letter-spacing: -0.2px;
        }}
        QListWidget#sw_question_list {{
            background: transparent;
            border: none;
            padding: 0px;
        }}
        QListWidget#sw_question_list::item,
        QListWidget#sw_question_list::item:selected,
        QListWidget#sw_question_list::item:hover {{
            background: transparent;
            border: none;
            padding: 0px;
            margin: 0px;
        }}
        QProgressBar#sw_thin_progress {{
            background-color: {tm.color('track')};
            border: none;
            border-radius: 2px;
        }}
        QProgressBar#sw_thin_progress::chunk {{
            background-color: {tm.color('accent')};
            border-radius: 2px;
        }}
        QListWidget#sw_attempt_strip {{
            background: transparent;
            border: none;
            padding: 0px;
        }}
        QListWidget#sw_attempt_strip::item {{
            background-color: {tm.color('surface_secondary')};
            border: 1px solid {tm.color('border')};
            border-radius: 15px;
            padding: 5px 12px;
            margin: 2px;
        }}
        QListWidget#sw_attempt_strip::item:hover {{
            background-color: {tm.color('surface_hover')};
        }}
        QListWidget#sw_attempt_strip::item:selected {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('text_main')};
            border: 1px solid {tm.color('success_border')};
        }}
        QFrame#sw_toolbar {{
            background-color: {tm.color('surface')};
            border: 1px solid {tm.color('border')};
            border-radius: 10px;
        }}
        QFrame#sw_vdivider {{
            background-color: {tm.color('border')};
            border: none;
        }}
        QToolButton#sw_icon_btn {{
            background: transparent;
            border: 1px solid transparent;
            border-radius: 7px;
            padding: 4px;
            min-width: 22px;
            min-height: 22px;
        }}
        QToolButton#sw_icon_btn:hover {{
            background-color: {tm.color('surface_hover')};
            border: 1px solid {tm.color('border')};
        }}
        QToolButton#sw_icon_btn:checked {{
            background-color: {tm.color('accent_primary_bg')};
            border: 1px solid {tm.color('success_border')};
        }}
        QToolButton#sw_icon_btn:disabled {{
            background: transparent;
        }}
        QToolButton#sw_icon_btn::menu-indicator {{
            image: none;
            width: 0px;
        }}
        QPushButton#sw_zoom_btn {{
            background: transparent;
            color: {tm.color('text_main')};
            border: 1px solid transparent;
            border-radius: 7px;
            padding: 4px 6px;
            min-width: 44px;
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#sw_zoom_btn:hover {{
            background-color: {tm.color('surface_hover')};
            border: 1px solid {tm.color('border')};
        }}
        QSpinBox#sw_page_spin {{
            padding: 4px 4px;
            font-weight: 600;
        }}
        QScrollArea#sw_reader_desk, QWidget#sw_reader_desk_inner {{
            background-color: {tm.color('surface_secondary')};
            border: none;
            border-radius: 10px;
        }}
        QFrame#sw_empty_state {{
            background-color: {tm.color('surface')};
            border: 1px dashed {tm.color('border_strong')};
            border-radius: 12px;
        }}
        QLabel#sw_banner_text {{
            color: {tm.color('text_main')};
            font-size: 13px;
        }}
        QLabel#sw_label {{
            color: {tm.color('text_sub')};
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.4px;
        }}
        QTextBrowser#sw_statement {{
            background-color: {tm.color('surface')};
            color: {tm.color('text_main')};
            border: 1px solid {tm.color('border')};
            border-radius: 10px;
            padding: 8px 10px;
            font-size: 13px;
        }}
        QPlainTextEdit#sw_mono {{
            font-family: Consolas, 'Cascadia Mono', monospace;
            font-size: 12px;
        }}
        QPushButton#sw_outcome_btn {{
            background-color: {tm.color('surface')};
            color: {tm.color('text_sub')};
            border: 1px solid {tm.color('border')};
            border-radius: 14px;
            padding: 5px 11px;
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#sw_outcome_btn:hover {{
            background-color: {tm.color('surface_hover')};
            color: {tm.color('text_main')};
        }}
        QPushButton#sw_outcome_btn[outcome="working"]:checked {{
            background-color: {tm.color('success_bg')};
            color: {tm.color('success_text')};
            border: 1px solid {tm.color('success_border')};
        }}
        QPushButton#sw_outcome_btn[outcome="wrong_output"]:checked {{
            background-color: {tm.color('warning_bg')};
            color: {tm.color('warning_text')};
            border: 1px solid {tm.color('warning_border')};
        }}
        QPushButton#sw_outcome_btn[outcome="compile_error"]:checked,
        QPushButton#sw_outcome_btn[outcome="runtime_error"]:checked {{
            background-color: {tm.color('danger_bg')};
            color: {tm.color('danger_text')};
            border: 1px solid {tm.color('danger_border')};
        }}
        QPushButton#sw_outcome_btn[outcome="untested"]:checked {{
            background-color: {tm.color('surface_secondary')};
            color: {tm.color('text_main')};
            border: 1px solid {tm.color('border_strong')};
        }}
        QFrame#sw_banner_card {{
            background-color: {tm.color('accent_primary_bg')};
            border: 1px solid {tm.color('success_border')};
            border-radius: 10px;
        }}
        QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
            background-color: {tm.color('input_bg')};
            color: {tm.color('text_main')};
            border: 1px solid {tm.color('input_border')};
            border-radius: 8px;
            padding: 6px 10px;
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
            border: 1.5px solid {tm.color('accent')};
        }}
        QListWidget {{
            background-color: {tm.color('surface')};
            color: {tm.color('text_main')};
            border: 1px solid {tm.color('border')};
            border-radius: 10px;
            padding: 4px;
        }}
        QListWidget::item {{
            padding: 8px 10px;
            border-radius: 6px;
        }}
        QListWidget::item:selected {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('accent')};
        }}
        QProgressBar {{
            background-color: {tm.color('track')};
            border: none;
            border-radius: 4px;
        }}
        QProgressBar::chunk {{
            background-color: {tm.color('accent')};
            border-radius: 4px;
        }}
        QSplitter::handle {{
            background-color: {tm.color('border')};
        }}
    """


def apply_study_workspace_theme(widget: QWidget) -> None:
    tm = ThemeManager.instance()
    widget.setStyleSheet(build_study_workspace_qss(tm))

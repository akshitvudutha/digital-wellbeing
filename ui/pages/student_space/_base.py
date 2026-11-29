"""
ui/pages/student_space/_base.py — Shared helpers for Student Space 2.0 tabs.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from ui.theme import ThemeManager


def make_scroll_page(parent: Optional[QWidget] = None) -> tuple[QWidget, QVBoxLayout, QScrollArea]:
    """Return (outer_widget, content_layout, scroll_area)."""
    outer = QWidget(parent)
    outer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    scroll = QScrollArea(outer)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setObjectName("ss_scroll")

    content = QWidget()
    content.setObjectName("ss_scroll_content")
    content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    layout = QVBoxLayout(content)
    layout.setContentsMargins(32, 24, 32, 32)
    layout.setSpacing(20)

    scroll.setWidget(content)

    root = QVBoxLayout(outer)
    root.setContentsMargins(0, 0, 0, 0)
    root.addWidget(scroll)

    return outer, layout, scroll


def make_card(object_name: str = "ss_card", parent: Optional[QWidget] = None) -> tuple[QFrame, QVBoxLayout]:
    """Return (card_frame, inner_layout)."""
    card = QFrame(parent)
    card.setObjectName(object_name)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(14)
    return card, layout


def section_title(text: str, parent: Optional[QWidget] = None) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setObjectName("ss_section_title")
    return lbl


def hint_label(text: str, parent: Optional[QWidget] = None) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setObjectName("ss_hint")
    lbl.setWordWrap(True)
    return lbl


def metric_label(value: str, caption: str, parent: Optional[QWidget] = None) -> QWidget:
    """Return a small metric block: big number + small caption below."""
    w = QWidget(parent)
    w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    vl = QVBoxLayout(w)
    vl.setContentsMargins(0, 0, 0, 0)
    vl.setSpacing(2)
    val = QLabel(value)
    val.setObjectName("ss_metric_value")
    cap = QLabel(caption)
    cap.setObjectName("ss_metric_caption")
    vl.addWidget(val, alignment=Qt.AlignmentFlag.AlignHCenter)
    vl.addWidget(cap, alignment=Qt.AlignmentFlag.AlignHCenter)
    return w


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget:
            widget.deleteLater()


SS_STYLE = """
    QWidget#ss_scroll_content, QScrollArea#ss_scroll {{
        background: {bg};
    }}
    QFrame#ss_card {{
        background: {card_bg};
        border: 1px solid {border};
        border-radius: 16px;
    }}
    QFrame#ss_inner_card {{
        background: {surface};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QLabel#ss_section_title {{
        color: {text_main}; font-size: 15px; font-weight: 700; letter-spacing: -0.2px;
    }}
    QLabel#ss_hint {{
        color: {text_sub}; font-size: 13px;
    }}
    QLabel#ss_metric_value {{
        color: {accent}; font-size: 28px; font-weight: 800; letter-spacing: -0.5px;
    }}
    QLabel#ss_metric_caption {{
        color: {text_muted}; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;
    }}
    QLabel#ss_session_row {{
        color: {text_sub}; padding: 6px 0;
        border-bottom: 1px solid {border};
    }}
    QLabel#ss_accent_badge {{
        color: {accent}; font-size: 12px; font-weight: 700; padding: 2px 10px;
        background: {accent_bg}; border: 1px solid {accent_border}; border-radius: 20px;
    }}
    QLabel#ss_warning_badge {{
        color: {warning_text}; font-size: 12px; font-weight: 700; padding: 2px 10px;
        background: {warning_bg}; border: 1px solid {warning_border}; border-radius: 20px;
    }}
    QLabel#ss_danger_badge {{
        color: {danger_text}; font-size: 12px; font-weight: 700; padding: 2px 10px;
        background: {danger_bg}; border: 1px solid {danger_border}; border-radius: 20px;
    }}
    QPushButton#ss_primary {{
        background: {accent}; color: #FFFFFF; border: none;
        border-radius: 10px; padding: 11px 20px; font-size: 14px; font-weight: 700;
    }}
    QPushButton#ss_primary:hover {{ background: {accent_hover}; }}
    QPushButton#ss_primary:focus {{ border: 2px solid {focus_ring}; }}
    QPushButton#ss_primary:disabled {{ background: {text_muted}; color: {border}; }}
    QPushButton#ss_danger {{
        background: {danger_bg}; color: {danger_text}; border: 1px solid {danger_border};
        border-radius: 8px; padding: 8px 14px; font-size: 13px; font-weight: 600;
    }}
    QPushButton#ss_danger:hover {{ background: {danger_text}; color: #FFFFFF; }}
    QFrame#ss_timer_ring {{
        background: {card_bg}; border: 1px solid {border}; border-radius: 20px;
    }}
    QLabel#ss_countdown {{
        color: {text_main}; font-size: 52px; font-weight: 800; letter-spacing: -2px;
    }}
    QLabel#ss_phase_label {{
        color: {accent}; font-size: 13px; font-weight: 700; letter-spacing: 1px;
    }}
    QLabel#ss_goal_label {{
        color: {text_main}; font-size: 16px; font-weight: 600;
    }}
    QLabel#ss_interval_label {{
        color: {text_sub}; font-size: 13px;
    }}
    QLabel#ss_streak_number {{
        color: {accent_amber}; font-size: 36px; font-weight: 800; letter-spacing: -1px;
    }}
    QLabel#ss_heatmap_label {{
        color: {text_muted}; font-size: 11px;
    }}
"""


def apply_ss_style(widget: QWidget) -> None:
    tm = ThemeManager.instance()
    widget.setStyleSheet(SS_STYLE.format(
        bg=tm.color("bg"),
        card_bg=tm.color("card_bg"),
        surface=tm.color("surface"),
        border=tm.color("border"),
        text_main=tm.color("text_main"),
        text_sub=tm.color("text_sub"),
        text_muted=tm.color("text_muted"),
        accent=tm.color("accent"),
        accent_hover=tm.color("accent_hover"),
        accent_bg=tm.color("accent_emerald_bg"),
        accent_border=tm.color("success_border"),
        accent_amber=tm.color("accent_amber"),
        warning_text=tm.color("warning_text"),
        warning_bg=tm.color("warning_bg"),
        warning_border=tm.color("warning_border"),
        danger_text=tm.color("danger_text"),
        danger_bg=tm.color("danger_bg"),
        danger_border=tm.color("danger_border"),
        focus_ring=tm.color("focus_ring"),
    ))

"""
ui/pages/dashboard.py — Redesigned Home Dashboard for Notch.
Uses the global Notch design system (PageHeader/SectionHeader, StatCard hierarchy,
EmptyState, StatusBadge, EntityRow, and CategoryProportionBar) with clear asymmetric
visual weight between Screen Time, Focus Readiness, Top Applications, and Categories.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Callable, Optional

from tracker.categorizer import display_name as get_display_name
from PySide6.QtCore import Qt, QSize, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from analytics.engine import AnalyticsEngine
from core.constants import CATEGORY_COLORS, CATEGORY_ICONS, AppCategory
from ui.icons import get_icon, get_pixmap
from ui.theme import PAGE_MARGIN_H, PAGE_MARGIN_V, SPACE_LG, ThemeManager
from ui.widgets.empty_state import EmptyState
from ui.widgets.entity_row import EntityRow
from ui.widgets.fluent import IconButton
from ui.widgets.hero_card import CategoryProportionBar
from ui.widgets.page_header import SectionHeader, create_page_scroll_area
from ui.widgets.stat_card import StatCard
from ui.widgets.status_badge import StatusBadge


class DashboardPage(QWidget):
    """Executive Home Dashboard for Digital Wellbeing."""

    request_screen_time_details = Signal()
    request_focus_session = Signal()
    request_category_details = Signal(str)
    request_app_details = Signal(str)

    def __init__(
        self,
        on_global_refresh: Optional[Callable[[], None]] = None,
        navigate_callback: Optional[Callable[[int], None]] = None,
        tracker=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._on_global_refresh = on_global_refresh
        self._navigate = navigate_callback
        self._tracker = tracker
        self._engine = AnalyticsEngine()
        self._setup_ui()
        self._refresh()

        self._timer = QTimer(self)
        self._timer.setInterval(30_000)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()

        ThemeManager.instance().theme_changed.connect(self._apply_theme)
        self._apply_theme(ThemeManager.instance().is_dark)

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(PAGE_MARGIN_H, PAGE_MARGIN_V, PAGE_MARGIN_H, PAGE_MARGIN_V)
        main_layout.setSpacing(SPACE_LG)

        # ── 1. Header Row ─────────────────────────────────────────────────────
        header = QHBoxLayout()
        header.setSpacing(SPACE_LG)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)

        self._greeting_label = QLabel("Good morning")
        self._greeting_label.setObjectName("dashboard_greeting")
        self._greeting_label.setProperty("role", "page_title")

        self._context_label = QLabel("")
        self._context_label.setObjectName("dashboard_context")
        self._context_label.setProperty("role", "page_subtitle")
        self._context_label.setWordWrap(True)
        self._context_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self._date_label = QLabel("")
        self._date_label.setObjectName("dashboard_date")
        self._date_label.setProperty("role", "muted")

        title_box.addWidget(self._greeting_label)
        title_box.addWidget(self._context_label)
        title_box.addWidget(self._date_label)
        header.addLayout(title_box, 1)

        header_actions = QHBoxLayout()
        header_actions.setSpacing(10)
        header_actions.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._tracking_badge = StatusBadge("TRACKING ACTIVE", variant="active", show_dot=True)
        self._tracking_badge.setToolTip("Real-time background screen time tracking status")
        header_actions.addWidget(self._tracking_badge)

        self._refresh_btn = IconButton("↻")
        self._refresh_btn.setToolTip("Refresh Data")
        self._refresh_btn.setAccessibleName("Refresh dashboard data")
        self._is_refreshing = False
        self._refresh_btn.clicked.connect(self._trigger_refresh)
        header_actions.addWidget(self._refresh_btn)

        header.addLayout(header_actions)
        main_layout.addLayout(header)

        # ── 2. Scrollable Content Body ────────────────────────────────────────
        scroll, _inner, self._inner_layout = create_page_scroll_area(
            margins=(0, 0, 0, 0),
            spacing=SPACE_LG,
            parent=self,
        )
        main_layout.addWidget(scroll, 1)

        # ── 3. Band 1: Asymmetric Overview Hero (Screen Time 3 : Focus Readiness 2)
        hero_grid = QHBoxLayout()
        hero_grid.setSpacing(SPACE_LG)

        # Left (stretch=3): Prominent Screen Time Hero + Compact Engagement Breakdown
        metrics_col = QVBoxLayout()
        metrics_col.setSpacing(12)

        self._screen_time_card = StatCard(
            label="Today's Screen Time",
            value="0s",
            icon="clock",
            accent_color_key="accent",
            subtext="Click to view full breakdown",
            featured=True,
        )
        self._screen_time_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self._screen_time_card.card_clicked.connect(self.request_screen_time_details.emit)
        metrics_col.addWidget(self._screen_time_card)

        sub_metrics_row = QHBoxLayout()
        sub_metrics_row.setSpacing(12)

        self._active_time_card = StatCard(
            label="Active Time",
            value="0s",
            icon="usage",
            accent_color_key="accent",
            subtext="0% of total session time",
            compact=True,
        )
        self._idle_time_card = StatCard(
            label="Idle Time",
            value="0s",
            icon="hourglass",
            accent_color_key="accent_amber",
            subtext="0% of total session time",
            compact=True,
        )
        sub_metrics_row.addWidget(self._active_time_card)
        sub_metrics_row.addWidget(self._idle_time_card)
        metrics_col.addLayout(sub_metrics_row)

        hero_grid.addLayout(metrics_col, stretch=3)

        # Right (stretch=2): Focus Readiness & Daily Wellbeing Status
        self._focus_card = QFrame()
        self._focus_card.setObjectName("v2_card")
        focus_layout = QVBoxLayout(self._focus_card)
        focus_layout.setContentsMargins(20, 18, 20, 18)
        focus_layout.setSpacing(10)

        focus_hdr = QHBoxLayout()
        focus_hdr.setSpacing(8)
        self._focus_hdr = SectionHeader("Focus Readiness")
        self._focus_badge = StatusBadge("STANDBY", variant="neutral")
        focus_hdr.addWidget(self._focus_hdr, 1)
        focus_hdr.addWidget(self._focus_badge)
        focus_layout.addLayout(focus_hdr)

        self._focus_headline_lbl = QLabel("Ready for deep focus")
        self._focus_headline_lbl.setObjectName("dashboard_focus_headline")
        focus_layout.addWidget(self._focus_headline_lbl)

        self._focus_status_lbl = QLabel("No session active. Ready to eliminate distractions.")
        self._focus_status_lbl.setProperty("role", "muted")
        self._focus_status_lbl.setWordWrap(True)
        focus_layout.addWidget(self._focus_status_lbl)

        # Read-only wellbeing posture summary (tonal inset, no duplicate sidebar links)
        self._posture_panel = QFrame()
        self._posture_panel.setObjectName("dashboard_posture_inset")
        self._posture_panel.setProperty("surface", "subtle")
        posture_layout = QVBoxLayout(self._posture_panel)
        posture_layout.setContentsMargins(12, 10, 12, 10)
        posture_layout.setSpacing(6)

        self._posture_shield_val = self._add_posture_row(posture_layout, "Focus Shield")
        self._posture_locker_val = self._add_posture_row(posture_layout, "App Locker")
        self._posture_limits_val = self._add_posture_row(posture_layout, "Limits & SleepGuard")
        focus_layout.addWidget(self._posture_panel)

        focus_layout.addStretch(1)

        self._start_focus_btn = QPushButton("Start Focus Session")
        self._start_focus_btn.setObjectName("btn_primary")
        self._start_focus_btn.setProperty("primary", True)
        self._start_focus_btn.setProperty("variant", "primary")
        self._start_focus_btn.setProperty("mouse_focus_clears", True)
        self._start_focus_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._start_focus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_focus_btn.setIconSize(QSize(14, 14))
        self._start_focus_btn.setMinimumHeight(38)
        self._start_focus_btn.clicked.connect(self.request_focus_session.emit)
        focus_layout.addWidget(self._start_focus_btn)

        hero_grid.addWidget(self._focus_card, stretch=2)
        self._inner_layout.addLayout(hero_grid)

        # ── 4. Band 2: Top Applications & Category Allocation (Side-by-Side) ─
        breakdown_grid = QHBoxLayout()
        breakdown_grid.setSpacing(SPACE_LG)

        # Left (stretch=5): Top Applications
        self._apps_card = QFrame()
        self._apps_card.setObjectName("v2_card")
        apps_layout = QVBoxLayout(self._apps_card)
        apps_layout.setContentsMargins(20, 18, 20, 18)
        apps_layout.setSpacing(10)

        self._apps_hdr = SectionHeader("Top Applications", action_text="Full breakdown →")
        self._apps_hdr.action_clicked.connect(self.request_screen_time_details.emit)
        apps_layout.addWidget(self._apps_hdr)

        self._apps_container = QVBoxLayout()
        self._apps_container.setContentsMargins(0, 0, 0, 0)
        self._apps_container.setSpacing(4)
        apps_layout.addLayout(self._apps_container)
        apps_layout.addStretch(1)
        breakdown_grid.addWidget(self._apps_card, stretch=5)

        # Right (stretch=4): Category Allocation
        self._cats_card = QFrame()
        self._cats_card.setObjectName("v2_card")
        cats_layout = QVBoxLayout(self._cats_card)
        cats_layout.setContentsMargins(20, 18, 20, 18)
        cats_layout.setSpacing(10)

        self._cats_hdr = SectionHeader("Category Allocation")
        cats_layout.addWidget(self._cats_hdr)

        self._category_bar = CategoryProportionBar(self._cats_card)
        self._category_bar.setFixedHeight(8)
        self._category_bar.hide()
        cats_layout.addWidget(self._category_bar)

        self._cats_container = QVBoxLayout()
        self._cats_container.setContentsMargins(0, 0, 0, 0)
        self._cats_container.setSpacing(4)
        cats_layout.addLayout(self._cats_container)
        cats_layout.addStretch(1)
        breakdown_grid.addWidget(self._cats_card, stretch=4)

        self._inner_layout.addLayout(breakdown_grid)
        self._inner_layout.addStretch(1)

    @staticmethod
    def _add_posture_row(parent_layout: QVBoxLayout, label: str) -> QLabel:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        key_lbl = QLabel(label)
        key_lbl.setProperty("role", "muted")
        val_lbl = QLabel("—")
        val_lbl.setObjectName("dashboard_posture_val")
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(key_lbl)
        row.addStretch()
        row.addWidget(val_lbl)
        parent_layout.addLayout(row)
        return val_lbl

    def _apply_theme(self, is_dark: bool) -> None:
        tm = ThemeManager.instance()
        self._start_focus_btn.setIcon(get_icon("play", color="#FFFFFF", size=13))
        self.setStyleSheet(f"""
            QLabel#dashboard_focus_headline {{
                font-size: 20px;
                font-weight: 700;
                color: {tm.color('text_main')};
                letter-spacing: -0.3px;
                background: transparent;
            }}
            QLabel#dashboard_posture_val {{
                font-size: 12px;
                font-weight: 600;
                color: {tm.color('text_main')};
                background: transparent;
            }}
        """)

    def _nav_to(self, index: int) -> None:
        if self._navigate:
            self._navigate(index)

    def _trigger_refresh(self) -> None:
        if getattr(self, "_is_refreshing", False):
            return
        self._is_refreshing = True
        self._refresh_btn.set_spinning(True)

        if self._on_global_refresh:
            self._on_global_refresh()
        else:
            self._refresh()

        QTimer.singleShot(600, self._finish_refresh)

    def _finish_refresh(self) -> None:
        self._refresh_btn.set_spinning(False)
        self._is_refreshing = False

    @staticmethod
    def get_greeting_and_context(
        now: datetime, name: str = "", screen_time_s: float = 0.0, formatted_time: str = ""
    ) -> tuple[str, str]:
        """
        Determines the time-aware greeting and contextual message based on local system time.
        Time periods:
          - Morning (05:00 - 11:59)
          - Afternoon (12:00 - 16:59)
          - Evening (17:00 - 21:59)
          - Late-Night (22:00 - 23:59)
          - Very Late Hours (00:00 - 04:59)
        """
        hour = now.hour
        day_seed = now.timetuple().tm_yday

        if 5 <= hour < 12:
            base_greeting = "Good morning"
        elif 12 <= hour < 17:
            base_greeting = "Good afternoon"
        elif 17 <= hour < 22:
            base_greeting = "Good evening"
        else:
            base_greeting = "Good night"

        greeting = f"{base_greeting}, {name}" if name else base_greeting

        if 0 <= hour < 5:
            very_late_with_name = (
                f"Still going, {name}? It's well past midnight. Give yourself a proper break."
                if name
                else "Still going? It's well past midnight. Give yourself a proper break."
            )
            messages = [
                very_late_with_name,
                "Late hours add up quietly. Rest when you're ready.",
                "Tomorrow is already here. A quiet night awaits.",
                "Past midnight. Consider saving your work and catching some rest.",
            ]
            context = messages[day_seed % len(messages)]
        elif 22 <= hour < 24:
            messages = [
                "The day's winding down. Maybe your screen time should too.",
                "It's getting late. Your screen can wait until tomorrow.",
                "Tomorrow will still be there. Give yourself a proper break.",
                "Still going? It might be a good time to call it a night.",
            ]
            context = messages[day_seed % len(messages)]
        elif 17 <= hour < 22:
            messages = [
                "A little more focus, or a little more rest?",
                "Wrapping up your priorities for today.",
                "Time to review the day and unwind.",
                "The evening is yours. Pace yourself.",
            ]
            context = messages[day_seed % len(messages)]
        elif 12 <= hour < 17:
            if screen_time_s >= 60 and formatted_time:
                context = f"You've spent {formatted_time} on your computer today."
            else:
                messages = [
                    "Steady progress makes the day.",
                    "Keep your momentum going into the afternoon.",
                    "Focus where it matters most this afternoon.",
                ]
                context = messages[day_seed % len(messages)]
        else:
            messages = [
                "Your day is yours. Make it count.",
                "Ready for a focused, intentional day?",
                "Start with what matters most today.",
                "A fresh start to work on what matters.",
            ]
            context = messages[day_seed % len(messages)]

        return greeting, context

    @staticmethod
    def _clear_container(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _read_wellbeing_posture(self, fm) -> tuple[str, str, str]:
        """Read current shield/locker/limit posture directly without spinning up background services."""
        mode_name = fm.current_mode.replace("_", " ").title() if hasattr(fm, "current_mode") else "Custom"
        sites_count = len(getattr(fm, "current_mode_websites", []) or [])
        strict_flag = "Strict PIN" if getattr(fm, "is_strict", False) else "Standard"
        shield_str = f"{mode_name} · {sites_count} {'site' if sites_count == 1 else 'sites'} ({strict_flag})"

        repo = self._engine._repo
        try:
            locker_on = repo.get_setting("app_locker_enabled") == "true"
            locked_count = len(repo.get_locked_apps())
            locker_str = f"Armed · {locked_count} {'app' if locked_count == 1 else 'apps'}" if locker_on else (
                f"Off · {locked_count} queued" if locked_count else "Off"
            )
        except Exception:
            locker_str = "Off"

        try:
            raw_app_limits = json.loads(repo.get_setting("app_limits") or "{}")
            app_limit_n = sum(1 for v in raw_app_limits.values() if isinstance(v, dict) and v.get("limit_seconds", 0) > 0)
            raw_web_limits = json.loads(repo.get_setting("website_limits") or "{}")
            web_limit_n = sum(
                1 for dom_map in raw_web_limits.values() if isinstance(dom_map, dict)
                for r in dom_map.values() if isinstance(r, dict) and r.get("limit_seconds", 0) > 0
            )
            budgets_n = len(repo.get_active_budgets())
            limits_total = app_limit_n + web_limit_n + budgets_n
        except Exception:
            limits_total = 0

        try:
            from settings.manager import SettingsManager
            sm = SettingsManager()
            sg_str = f"SleepGuard {sm.idle_timeout_minutes}m" if sm.sleepguard_enabled else "SleepGuard Off"
        except Exception:
            sg_str = "SleepGuard Ready"

        limits_word = f"{limits_total} {'limit' if limits_total == 1 else 'limits'}" if limits_total else "No limits"
        limits_sg_str = f"{limits_word} · {sg_str}"
        return shield_str, locker_str, limits_sg_str

    def _refresh(self) -> None:
        now = datetime.now()
        from settings.manager import SettingsManager
        user_name = SettingsManager().display_name

        summary = self._engine.get_today_summary()
        formatted_total = self._engine.format_duration(summary.total_screen_time_s)
        formatted_active = self._engine.format_duration(summary.active_time_s)
        formatted_idle = self._engine.format_duration(summary.idle_time_s)

        greeting, context_msg = self.get_greeting_and_context(
            now, user_name, summary.total_screen_time_s, formatted_total
        )
        self._greeting_label.setText(greeting)
        self._context_label.setText(context_msg)
        self._date_label.setText(date.today().strftime("%A, %B %d, %Y"))

        comp = self._engine.get_yesterday_comparison()
        pct = comp.get("pct_change")
        trend_text = None
        trend_dir = None

        if pct is not None and not comp.get("yesterday_was_zero", False):
            if pct > 0:
                trend_text = f"↑ {abs(pct):.1f}% vs yesterday"
                trend_dir = "warning"
            elif pct < 0:
                trend_text = f"↓ {abs(pct):.1f}% vs yesterday"
                trend_dir = "positive"
            else:
                trend_text = "Equal to yesterday"
                trend_dir = "neutral"

        # 1. Tracking Badge Status
        if hasattr(self, "_tracking_badge"):
            if getattr(self, "_tracker", None):
                try:
                    if not self._tracker.is_running:
                        self._tracking_badge.set_variant("neutral")
                        self._tracking_badge.set_text("TRACKING STOPPED")
                    elif self._tracker.is_paused:
                        self._tracking_badge.set_variant("warning")
                        self._tracking_badge.set_text("TRACKING PAUSED")
                    else:
                        st = self._tracker.get_debug_state()
                        if st.get("is_idle", False):
                            self._tracking_badge.set_variant("warning")
                            self._tracking_badge.set_text("IDLE DETECTED")
                        else:
                            proc = st.get("process_name", "")
                            if proc and proc != "None":
                                self._tracking_badge.set_variant("active")
                                self._tracking_badge.set_text(f"ACTIVE: {proc.upper()}")
                            else:
                                self._tracking_badge.set_variant("active")
                                self._tracking_badge.set_text("TRACKING ACTIVE")
                except Exception:
                    self._tracking_badge.set_variant("active")
                    self._tracking_badge.set_text("TRACKING ACTIVE")
            else:
                self._tracking_badge.set_variant("active")
                self._tracking_badge.set_text("TRACKING ACTIVE")

        # 2. Screen Time & Engagement Cards
        total_session_s = max(summary.total_computer_session_s, 1.0)
        total_active_s = max(summary.active_time_s, 1.0)
        formatted_total_session = self._engine.format_duration(summary.total_computer_session_s)

        self._screen_time_card.set_metric(formatted_active)
        self._screen_time_card.set_subtext(
            f"Active: {formatted_active} • Total session: {formatted_total_session} (incl. {formatted_idle} idle)"
        )
        self._screen_time_card.set_trend(trend_text, direction=trend_dir)

        active_pct = int((summary.active_time_s / total_session_s) * 100)
        idle_pct = int((summary.idle_time_s / total_session_s) * 100)

        self._active_time_card.set_metric(formatted_active)
        self._active_time_card.set_subtext(f"{active_pct}% of total session time")

        self._idle_time_card.set_metric(formatted_idle)
        self._idle_time_card.set_subtext(f"{idle_pct}% of total session time")

        # 3. Focus Readiness & Wellbeing Posture
        from protection.focus_manager import FocusManager
        fm = FocusManager.instance()
        shield_str, locker_str, limits_sg_str = self._read_wellbeing_posture(fm)
        self._posture_shield_val.setText(shield_str)
        self._posture_locker_val.setText(locker_str)
        self._posture_limits_val.setText(limits_sg_str)

        if fm.is_active:
            m, s = divmod(fm.remaining_seconds, 60)
            mode_name = fm.current_mode.replace("_", " ").title() if hasattr(fm, "current_mode") else "Focus"
            self._focus_badge.set_text("ACTIVE")
            self._focus_badge.set_variant("active")
            self._focus_badge.set_dot_visible(True)
            self._focus_headline_lbl.setText(f"{m:02d}:{s:02d} remaining")
            self._focus_status_lbl.setText(f"{mode_name} session active · Distraction shields enforced.")
            self._start_focus_btn.setText("Manage Active Focus")
        else:
            self._focus_badge.set_text("READY" if summary.focus_session_time_s > 0 else "STANDBY")
            self._focus_badge.set_variant("active" if summary.focus_session_time_s > 0 else "neutral")
            self._focus_badge.set_dot_visible(summary.focus_session_time_s > 0)
            if summary.focus_session_time_s > 0:
                focus_fmt = self._engine.format_duration(summary.focus_session_time_s)
                self._focus_headline_lbl.setText(f"{focus_fmt} focused today")
                self._focus_status_lbl.setText("Focus time recorded today. Start another block when ready.")
            else:
                self._focus_headline_lbl.setText("Ready for deep focus")
                self._focus_status_lbl.setText("No session active. Eliminate distractions with one click.")
            self._start_focus_btn.setText("Start Focus Session")

        # 4. Top Applications
        self._clear_container(self._apps_container)
        top_apps = [a for a in summary.top_apps if a.get("total_s", 0) > 0]
        self._apps_hdr.set_count_text(f"{len(top_apps)}" if top_apps else "")

        if not top_apps:
            self._apps_container.addWidget(
                EmptyState(
                    icon_name="apps",
                    title="No application activity yet",
                    description="Active windows and app durations will appear here.",
                    compact=True,
                )
            )
        else:
            top_duration = float(top_apps[0].get("total_s", 1.0))
            for app in top_apps[:4]:
                dur_s = float(app.get("total_s", 0))
                proc = app["process_name"]
                name = app.get("display_name") or get_display_name(proc)
                formatted_dur = self._engine.format_duration(dur_s)
                progress_val = dur_s / max(top_duration, 1.0)

                row = EntityRow(
                    primary_text=name,
                    secondary_text=f"{int(dur_s / total_active_s * 100)}% of screen time",
                    icon=proc,
                    progress=progress_val,
                    trailing_text=formatted_dur,
                    entity_id=proc,
                )
                row.clicked.connect(self.request_app_details.emit)
                self._apps_container.addWidget(row)

        # 5. Category Allocation
        self._clear_container(self._cats_container)
        category_breakdown = [c for c in summary.category_breakdown if float(c.get("total_s", 0.0)) > 0]

        if not category_breakdown:
            self._cats_hdr.set_count_text("")
            self._category_bar.hide()
            self._cats_container.addWidget(
                EmptyState(
                    icon_name="bar_chart",
                    title="No category split yet",
                    description="Category proportions populate once activity is tracked.",
                    compact=True,
                )
            )
        else:
            sorted_cats = sorted(category_breakdown, key=lambda x: float(x.get("total_s", 0.0)), reverse=True)
            self._cats_hdr.set_count_text(f"{len(sorted_cats)}")
            self._category_bar.set_segments(sorted_cats, summary.active_time_s)
            self._category_bar.show()

            for item in sorted_cats[:4]:
                dur = float(item.get("total_s", 0.0))
                cat_name = item["category"]
                cat_str = cat_name.value if hasattr(cat_name, "value") else str(cat_name)
                formatted_dur = self._engine.format_duration(dur)
                cat_pct = int(dur / total_active_s * 100)

                try:
                    cat_enum = cat_name if isinstance(cat_name, AppCategory) else AppCategory(cat_str.title())
                except ValueError:
                    cat_enum = AppCategory.OTHER
                cat_icon = CATEGORY_ICONS.get(cat_enum, "apps")
                cat_color = CATEGORY_COLORS.get(cat_enum, ThemeManager.instance().color("accent"))
                cat_pixmap = get_pixmap(cat_icon, color=cat_color, size=18)

                row = EntityRow(
                    primary_text=cat_str,
                    secondary_text=f"{cat_pct}% of screen time",
                    icon=cat_pixmap,
                    progress=dur / total_active_s,
                    trailing_text=formatted_dur,
                    entity_id=cat_str,
                )
                row.clicked.connect(self.request_category_details.emit)
                self._cats_container.addWidget(row)

    def on_data_changed(self) -> None:
        self._refresh()

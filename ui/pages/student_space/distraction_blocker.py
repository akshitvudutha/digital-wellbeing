"""
ui/pages/student_space/distraction_blocker.py — Distraction Blocker tab for Student Space 2.0.
Genuine Windows OS-level blocking:
- App-level focus enforcement (via FocusManager allowlist / blocklist)
- Website blocking via hosts-file DNS sinkholing (WebsiteBlocker)
- Per-study-profile app and domain configuration
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget, QInputDialog,
)

from database.repository import Repository
from protection.focus_manager import FocusManager, STUDENT_FOCUS_PROFILES
from protection.website_blocker import WebsiteBlocker
from ui.pages.student_space._base import (
    apply_ss_style, clear_layout, hint_label, make_card,
    make_scroll_page, section_title,
)
from ui.theme import ThemeManager


WEBSITE_PRESETS = {
    "Social Media": ["instagram.com", "tiktok.com", "twitter.com", "x.com", "facebook.com", "snapchat.com"],
    "Video & Streaming": ["youtube.com", "netflix.com", "twitch.tv", "disneyplus.com", "primevideo.com"],
    "Gaming & Forums": ["reddit.com", "steamcommunity.com", "discord.com", "roblox.com"],
}


class DistractionBlockerTab(QWidget):
    """Tab 3 — Configure real OS-level app & website distraction blocking."""

    def __init__(
        self,
        repo: Repository,
        focus_mgr: Optional[FocusManager] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._focus_mgr = focus_mgr or FocusManager.instance(repo)
        self._blocker = WebsiteBlocker()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._page, self._layout, _ = make_scroll_page(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._page)

        self._build_ui()

        ThemeManager.instance().theme_changed.connect(lambda _: apply_ss_style(self))
        apply_ss_style(self)

        self._focus_mgr.focus_state_changed.connect(lambda _: self._refresh_status())
        self.refresh()

    def _build_ui(self) -> None:
        # Header
        header = QVBoxLayout()
        title = QLabel("Distraction Blocker")
        title.setObjectName("page_title")
        sub = QLabel("Genuine Windows OS-level protection against apps and websites during study sessions.")
        sub.setObjectName("page_subtitle")
        header.addWidget(title)
        header.addWidget(subtitle if (subtitle := sub) else sub)
        self._layout.addLayout(header)

        # Status Banner
        self._status_card, status_inner = make_card("ss_inner_card")
        status_row = QHBoxLayout()
        self._status_badge = QLabel("INACTIVE")
        self._status_badge.setObjectName("ss_accent_badge")
        self._status_text = QLabel("Blocking activates automatically when you start any Focus Mode session.")
        self._status_text.setObjectName("ss_hint")
        status_row.addWidget(self._status_badge)
        status_row.addSpacing(10)
        status_row.addWidget(self._status_text, 1)
        status_inner.addLayout(status_row)
        self._layout.addWidget(self._status_card)

        # Profile Selector
        profile_card, profile_inner = make_card("ss_card")
        p_row = QHBoxLayout()
        p_label = QLabel("Configure Profile:")
        p_label.setObjectName("ss_section_title")
        self._profile_combo = QComboBox()
        self._profile_combo.setMinimumWidth(200)
        for key, name in STUDENT_FOCUS_PROFILES.items():
            self._profile_combo.addItem(f"{name} ({key})", key)
        self._profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        p_row.addWidget(p_label)
        p_row.addWidget(self._profile_combo)
        p_row.addStretch()
        profile_inner.addLayout(p_row)
        self._layout.addWidget(profile_card)

        # Allowed Apps for Profile
        apps_card, apps_inner = make_card("ss_card")
        app_title_row = QHBoxLayout()
        app_title_row.addWidget(section_title("Allowed Applications for this Profile"))
        app_title_row.addStretch()
        add_app_btn = QPushButton("+ Add Application")
        add_app_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_app_btn.clicked.connect(self._add_app)
        app_title_row.addWidget(add_app_btn)
        suggest_btn = QPushButton("Auto-Detect Productivity Apps")
        suggest_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        suggest_btn.clicked.connect(self._suggest_apps)
        app_title_row.addWidget(suggest_btn)
        apps_inner.addLayout(app_title_row)

        apps_inner.addWidget(
            hint_label(
                "Study profiles use an ALLOWLIST model: only apps listed below can remain active during study. "
                "All other user-facing apps will be minimized or blocked."
            )
        )
        self._apps_layout = QVBoxLayout()
        self._apps_layout.setSpacing(6)
        apps_inner.addLayout(self._apps_layout)
        self._layout.addWidget(apps_card)

        # Blocked Websites for Profile
        web_card, web_inner = make_card("ss_card")
        web_title_row = QHBoxLayout()
        web_title_row.addWidget(section_title("Blocked Websites & Domains"))
        web_title_row.addStretch()
        add_web_btn = QPushButton("+ Add Domain")
        add_web_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_web_btn.clicked.connect(self._add_website)
        web_title_row.addWidget(add_web_btn)
        web_inner.addLayout(web_title_row)

        web_inner.addWidget(
            hint_label(
                "Websites listed below are redirected to localhost via Windows hosts file sinkholing "
                "during active sessions. Requires standard Windows permissions."
            )
        )

        # Presets row
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Add preset pack:"))
        for pname, pdomains in WEBSITE_PRESETS.items():
            btn = QPushButton(f"+ {pname}")
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.clicked.connect(lambda _, doms=pdomains: self._add_preset_domains(doms))
            preset_row.addWidget(btn)
        preset_row.addStretch()
        web_inner.addLayout(preset_row)

        self._web_layout = QVBoxLayout()
        self._web_layout.setSpacing(6)
        web_inner.addLayout(self._web_layout)
        self._layout.addWidget(web_card)

        self._layout.addStretch()

    # ------------------------------------------------------------------
    @property
    def current_profile(self) -> str:
        data = self._profile_combo.currentData()
        return str(data) if data else "study"

    def _on_profile_changed(self) -> None:
        self._populate_apps()
        self._populate_websites()

    def _refresh_status(self) -> None:
        active = self._focus_mgr.is_active
        if active:
            self._status_badge.setText("ACTIVE ENFORCEMENT")
            self._status_badge.setObjectName("ss_danger_badge")
            mode = self._focus_mgr.current_mode
            self._status_text.setText(
                f"Distraction blocker is actively enforcing rules for '{mode}'. "
                f"{self._focus_mgr.remaining_seconds // 60}m remaining."
            )
        else:
            self._status_badge.setText("STANDBY")
            self._status_badge.setObjectName("ss_accent_badge")
            self._status_text.setText(
                "Blocker is on standby. Rules will be enforced automatically when you begin a study session."
            )
        apply_ss_style(self)

    def refresh(self) -> None:
        self._refresh_status()
        self._populate_apps()
        self._populate_websites()

    # ------------------------------------------------------------------
    # Apps Management
    # ------------------------------------------------------------------
    def _populate_apps(self) -> None:
        clear_layout(self._apps_layout)
        mode = self.current_profile
        apps = self._focus_mgr.get_mode_apps(mode)

        if not apps:
            empty = hint_label("No allowed apps specified yet. Click 'Auto-Detect' or '+ Add Application'.")
            self._apps_layout.addWidget(empty)
            return

        for app_name in sorted(apps):
            row = QHBoxLayout()
            lbl = QLabel(f"✔  {app_name}")
            lbl.setObjectName("ss_session_row")
            lbl.setWordWrap(True)
            row.addWidget(lbl, 1)

            remove_btn = QPushButton("Remove")
            remove_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            remove_btn.clicked.connect(lambda _, a=app_name: self._remove_app(a))
            row.addWidget(remove_btn)
            self._apps_layout.addLayout(row)

    def _add_app(self) -> None:
        mode = self.current_profile
        text, ok = QInputDialog.getText(
            self,
            "Allow Application",
            "Enter executable process name (e.g. code.exe, notion.exe, word.exe):",
        )
        if ok and text.strip():
            clean_name = text.strip().lower()
            if not clean_name.endswith(".exe"):
                clean_name += ".exe"
            current = self._focus_mgr.get_mode_apps(mode)
            if clean_name not in current:
                current.append(clean_name)
                self._focus_mgr.save_mode_apps(mode, current)
                self._populate_apps()

    def _suggest_apps(self) -> None:
        mode = self.current_profile
        suggested = self._focus_mgr.suggest_mode_apps(mode)
        if not suggested:
            QMessageBox.information(
                self,
                "Auto-Detect Apps",
                "Could not detect common productivity applications automatically. Please add manually.",
            )
            return
        current = self._focus_mgr.get_mode_apps(mode)
        added_count = 0
        for s in suggested:
            if s not in current:
                current.append(s)
                added_count += 1
        self._focus_mgr.save_mode_apps(mode, current)
        self._populate_apps()
        QMessageBox.information(
            self,
            "Apps Added",
            f"Added {added_count} detected productivity applications to '{mode}'.",
        )

    def _remove_app(self, app_name: str) -> None:
        mode = self.current_profile
        current = self._focus_mgr.get_mode_apps(mode)
        if app_name in current:
            current.remove(app_name)
            self._focus_mgr.save_mode_apps(mode, current)
            self._populate_apps()

    # ------------------------------------------------------------------
    # Websites Management
    # ------------------------------------------------------------------
    def _populate_websites(self) -> None:
        clear_layout(self._web_layout)
        mode = self.current_profile
        sites = self._focus_mgr.get_mode_websites(mode)

        if not sites:
            empty = hint_label("No websites blocked for this profile. Use a preset pack or click '+ Add Domain'.")
            self._web_layout.addWidget(empty)
            return

        for domain in sorted(sites):
            row = QHBoxLayout()
            lbl = QLabel(f"🚫  {domain}")
            lbl.setObjectName("ss_session_row")
            lbl.setWordWrap(True)
            row.addWidget(lbl, 1)

            remove_btn = QPushButton("Unblock")
            remove_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            remove_btn.clicked.connect(lambda _, d=domain: self._remove_website(d))
            row.addWidget(remove_btn)
            self._web_layout.addLayout(row)

    def _add_website(self) -> None:
        mode = self.current_profile
        text, ok = QInputDialog.getText(
            self,
            "Block Website",
            "Enter website domain (e.g. reddit.com, instagram.com, youtube.com):",
        )
        if ok and text.strip():
            success = self._focus_mgr.add_mode_website(mode, text.strip())
            if success:
                self._populate_websites()
            else:
                QMessageBox.warning(self, "Invalid Domain", "Please enter a valid website domain name.")

    def _add_preset_domains(self, domains: list[str]) -> None:
        mode = self.current_profile
        current = self._focus_mgr.get_mode_websites(mode)
        added = 0
        for d in domains:
            cleaned = self._blocker.clean_domain(d)
            if cleaned and cleaned not in current:
                current.append(cleaned)
                added += 1
        self._focus_mgr.save_mode_websites(mode, current)
        self._populate_websites()

    def _remove_website(self, domain: str) -> None:
        mode = self.current_profile
        self._focus_mgr.remove_mode_website(mode, domain)
        self._populate_websites()

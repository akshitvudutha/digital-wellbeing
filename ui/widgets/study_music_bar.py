"""Study music: built-in focus sounds, your own music folder and Spotify — inside Notch.

The header pill shows what's playing with previous / play-pause / next. Clicking it
opens a panel with sound tiles, volume, the music-folder player and Spotify.
Generated sounds and folder music play inside Notch (no browser); the transport
buttons fall back to Windows media keys so Spotify can be controlled too.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.icons import get_icon
from ui.theme import ThemeManager
from utils.focus_sounds import SOUNDS, FocusSoundPlayer, list_music_files
from utils.media_keys import (
    next_track,
    normalize_music_link,
    play_pause,
    previous_track,
    spotify_app_uri,
)

_SETTINGS_KEY = "study_music_playlists"
_KEY_FOLDER = "study_music_folder"
_KEY_VOLUME = "study_sound_volume"

QUICK_SOURCES = [("Spotify", "spotify:", "https://open.spotify.com/")]


def _panel_qss() -> str:
    tm = ThemeManager.instance()
    return f"""
        QFrame#sw_music_panel {{
            background-color: {tm.color('surface_elevated')};
            border: 1px solid {tm.color('border_strong')};
            border-radius: 16px;
        }}
        QLabel#mp_title {{ color: {tm.color('text_main')}; font-size: 15px; font-weight: 800; }}
        QLabel#mp_sub {{ color: {tm.color('text_sub')}; font-size: 11.5px; }}
        QLabel#mp_section {{ color: {tm.color('text_sub')}; font-size: 10.5px; font-weight: 800; letter-spacing: 0.6px; }}
        QLabel#mp_row_text {{ color: {tm.color('text_main')}; font-size: 12.5px; font-weight: 600; }}
        QToolButton#mp_tile {{
            background-color: {tm.color('surface_secondary')};
            color: {tm.color('text_main')};
            border: 1px solid {tm.color('border')};
            border-radius: 12px;
            padding: 10px 4px 8px 4px;
            font-size: 12px;
            font-weight: 600;
        }}
        QToolButton#mp_tile:hover {{
            background-color: {tm.color('surface_hover')};
            border: 1px solid {tm.color('border_hover')};
        }}
        QToolButton#mp_tile:checked {{
            background-color: {tm.color('accent_primary_bg')};
            color: {tm.color('accent')};
            border: 1px solid {tm.color('success_border')};
        }}
        QPushButton#mp_btn {{
            background-color: {tm.color('secondary_btn_bg')};
            color: {tm.color('secondary_btn_text')};
            border: 1px solid {tm.color('secondary_btn_border')};
            border-radius: 9px;
            padding: 6px 11px;
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#mp_btn:hover {{ background-color: {tm.color('secondary_btn_hover')}; }}
        QPushButton#mp_link {{
            background: transparent; border: none; color: {tm.color('text_sub')};
            font-size: 11.5px; padding: 2px 0; text-align: left;
        }}
        QPushButton#mp_link:hover {{ color: {tm.color('text_main')}; }}
        QFrame#mp_divider {{ background-color: {tm.color('border')}; border: none; }}
        QSlider::groove:horizontal {{ height: 4px; background: {tm.color('track')}; border-radius: 2px; }}
        QSlider::sub-page:horizontal {{ background: {tm.color('accent')}; border-radius: 2px; }}
        QSlider::handle:horizontal {{
            background: #FFFFFF; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
        }}
    """


class _MusicPanel(QFrame):
    def __init__(self, bar: "StudyMusicBar") -> None:
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setObjectName("sw_music_panel")
        self._bar = bar
        self.setFixedWidth(352)
        self.setStyleSheet(_panel_qss())

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        title = QLabel("Focus sounds")
        title.setObjectName("mp_title")
        lay.addWidget(title)
        sub = QLabel("Plays inside Notch and works offline. No browser, no ads, no recommendations.")
        sub.setObjectName("mp_sub")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        grid = QGridLayout()
        grid.setSpacing(8)
        self._tiles: dict[str, QToolButton] = {}
        for i, (key, (label, icon, desc)) in enumerate(SOUNDS.items()):
            t = QToolButton()
            t.setObjectName("mp_tile")
            t.setCheckable(True)
            t.setText(label)
            t.setToolTip(desc)
            t.setIcon(get_icon(icon, "text_main", 22))
            t.setIconSize(QSize(22, 22))
            t.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            t.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            t.setMinimumHeight(70)
            t.setCursor(Qt.CursorShape.PointingHandCursor)
            t.clicked.connect(lambda _c=False, k=key: self._bar.toggle_sound(k))
            self._tiles[key] = t
            grid.addWidget(t, i // 3, i % 3)
        lay.addLayout(grid)

        vol = QHBoxLayout()
        vol.setSpacing(8)
        vi = QLabel()
        vi.setPixmap(get_icon("volume", "text_sub", 16).pixmap(16, 16))
        vol.addWidget(vi)
        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setRange(0, 100)
        self._volume.setValue(int(bar.player.volume() * 100))
        self._volume.valueChanged.connect(lambda v: self._bar.set_volume(v / 100.0))
        vol.addWidget(self._volume, 1)
        lay.addLayout(vol)

        lay.addWidget(self._divider())

        sec = QLabel("YOUR MUSIC")
        sec.setObjectName("mp_section")
        lay.addWidget(sec)
        frow = QHBoxLayout()
        frow.setSpacing(8)
        fi = QLabel()
        fi.setPixmap(get_icon("folder", "text_sub", 18).pixmap(18, 18))
        frow.addWidget(fi)
        self._folder_lbl = QLabel("")
        self._folder_lbl.setObjectName("mp_row_text")
        self._folder_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        frow.addWidget(self._folder_lbl, 1)
        self._folder_play = QPushButton("Shuffle")
        self._folder_play.setObjectName("mp_btn")
        self._folder_play.setIcon(get_icon("play", "text_main", 13))
        self._folder_play.clicked.connect(self._bar.play_music_folder)
        frow.addWidget(self._folder_play)
        lay.addLayout(frow)
        choose = QPushButton("Choose a music folder…")
        choose.setObjectName("mp_link")
        choose.setCursor(Qt.CursorShape.PointingHandCursor)
        choose.clicked.connect(self._bar.choose_music_folder)
        lay.addWidget(choose)

        lay.addWidget(self._divider())

        srow = QHBoxLayout()
        srow.setSpacing(8)
        stxt = QVBoxLayout()
        stxt.setSpacing(1)
        s1 = QLabel("Spotify")
        s1.setObjectName("mp_row_text")
        s2 = QLabel("Opens the Spotify app. The play/skip buttons in the header control it too.")
        s2.setObjectName("mp_sub")
        s2.setWordWrap(True)
        stxt.addWidget(s1)
        stxt.addWidget(s2)
        srow.addLayout(stxt, 1)
        sp = QPushButton("Open")
        sp.setObjectName("mp_btn")
        sp.setIcon(get_icon("external", "text_main", 13))
        sp.clicked.connect(lambda: (self.hide(), self._bar.open_source("spotify:", "https://open.spotify.com/")))
        srow.addWidget(sp)
        lay.addLayout(srow)

        self._links_box = QVBoxLayout()
        self._links_box.setSpacing(2)
        lay.addLayout(self._links_box)
        add_link = QPushButton("+ Save a playlist link")
        add_link.setObjectName("mp_link")
        add_link.setCursor(Qt.CursorShape.PointingHandCursor)
        add_link.clicked.connect(lambda: (self.hide(), self._bar._prompt_add_playlist()))
        lay.addWidget(add_link)

    @staticmethod
    def _divider() -> QFrame:
        d = QFrame()
        d.setObjectName("mp_divider")
        d.setFixedHeight(1)
        return d

    def refresh(self) -> None:
        pl = self._bar.player
        active = pl.current_sound or pl.loading
        for k, t in self._tiles.items():
            t.setChecked(k == active)
            t.setIcon(get_icon(SOUNDS[k][1], "accent" if k == active else "text_main", 22))
            t.setText(SOUNDS[k][0] + ("  …" if pl.loading == k else ""))
        folder = self._bar.music_folder()
        if folder:
            n = len(list_music_files(folder))
            self._folder_lbl.setText(f"{Path(folder).name}  ·  {n} song{'s' if n != 1 else ''}")
        else:
            self._folder_lbl.setText("No folder chosen")
        self._folder_play.setEnabled(bool(folder))
        while self._links_box.count():
            item = self._links_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for p in self._bar.playlists():
            b = QPushButton(f"♪  {p['name']}")
            b.setObjectName("mp_link")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(p["url"])
            b.clicked.connect(lambda _c=False, u=p["url"]: (self.hide(), self._bar.open_link(u)))
            self._links_box.addWidget(b)


class StudyMusicBar(QFrame):
    """Pill-shaped music control for the study workspace header."""

    def __init__(self, settings=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("sw_music_bar")
        self._settings = settings
        self._engine = None
        self.player = FocusSoundPlayer(self)
        try:
            self.player.set_volume(float(self._get(_KEY_VOLUME, "0.5")))
        except ValueError:
            pass
        self.player.state_changed.connect(self._refresh_now_playing)
        self._panel: Optional[_MusicPanel] = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 4, 2)
        lay.setSpacing(2)

        self._menu_btn = QToolButton()
        self._menu_btn.setObjectName("sw_music_main")
        self._menu_btn.setIcon(get_icon("music", "accent", 16))
        self._menu_btn.setIconSize(QSize(16, 16))
        self._menu_btn.setText("Focus sounds")
        self._menu_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._menu_btn.setToolTip("Rain, ocean, brown noise, your music folder or Spotify")
        self._menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._menu_btn.setMaximumWidth(240)
        self._menu_btn.clicked.connect(self.toggle_panel)
        lay.addWidget(self._menu_btn)
        # Kept for callers/tests that read it.
        self._now_lbl = QLabel("")
        self._now_lbl.setVisible(False)

        self._transport: list[QToolButton] = []
        for icon, tip, slot in (
            ("skip_back", "Previous", self._prev),
            ("play", "Play / pause", self._toggle),
            ("skip_forward", "Next", self._next),
        ):
            b = QToolButton()
            b.setObjectName("sw_icon_btn")
            b.setIcon(get_icon(icon, "text_sub", 14))
            b.setIconSize(QSize(14, 14))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, f=slot: f())
            self._transport.append(b)
            lay.addWidget(b)
        self._play_btn = self._transport[1]

        self._poll = QTimer(self)
        self._poll.setInterval(2500)
        self._poll.timeout.connect(self._refresh_now_playing)

    # ─── settings helpers ───────────────────────────────────────────────────

    def _get(self, key: str, default: str = "") -> str:
        return self._settings.get(key, default) if self._settings is not None else default

    def _set(self, key: str, value: str) -> None:
        if self._settings is not None:
            self._settings.set(key, value)

    def music_folder(self) -> str:
        folder = self._get(_KEY_FOLDER, "")
        return folder if folder and Path(folder).is_dir() else ""

    def set_music_folder(self, folder: str) -> None:
        self._set(_KEY_FOLDER, folder)

    def set_volume(self, value: float) -> None:
        self.player.set_volume(value)
        self._set(_KEY_VOLUME, f"{self.player.volume():.2f}")

    # ─── Playlists (persisted in settings) ──────────────────────────────────

    def playlists(self) -> List[dict]:
        try:
            data = json.loads(self._get(_SETTINGS_KEY, "[]") or "[]")
            return [d for d in data if isinstance(d, dict) and d.get("url")]
        except Exception:
            return []

    def _save_playlists(self, items: List[dict]) -> None:
        self._set(_SETTINGS_KEY, json.dumps(items[:20]))

    def add_playlist(self, name: str, url: str) -> bool:
        clean = normalize_music_link(url)
        if not clean:
            return False
        items = [p for p in self.playlists() if p["url"] != clean]
        items.insert(0, {"name": (name or "").strip() or "My playlist", "url": clean})
        self._save_playlists(items)
        return True

    def remove_playlist(self, url: str) -> None:
        self._save_playlists([p for p in self.playlists() if p["url"] != url])

    def _prompt_add_playlist(self) -> None:
        url, ok = QInputDialog.getText(self, "Save a playlist link", "Paste a Spotify playlist or album link:")
        if not ok or not url.strip():
            return
        if not normalize_music_link(url):
            QMessageBox.information(
                self, "Link not supported",
                "Paste a link from Spotify, YouTube Music, JioSaavn, Apple Music, SoundCloud, Gaana or Amazon Music.",
            )
            return
        name, ok = QInputDialog.getText(self, "Save a playlist link", "Name:", text="Focus playlist")
        if ok:
            self.add_playlist(name, url)

    # ─── Panel ──────────────────────────────────────────────────────────────

    def toggle_panel(self) -> None:
        if self._panel is None:
            self._panel = _MusicPanel(self)
        if self._panel.isVisible():
            self._panel.hide()
            return
        self._panel.setStyleSheet(_panel_qss())
        self._panel.refresh()
        self._panel.adjustSize()
        anchor = self.mapToGlobal(QPoint(self.width() - self._panel.width(), self.height() + 6))
        self._panel.move(anchor)
        self._panel.show()

    def toggle_sound(self, key: str) -> None:
        if self.player.current_sound == key or self.player.loading == key:
            self.player.stop()
        else:
            self.player.play_sound(key)
        if self._panel is not None:
            self._panel.refresh()

    def choose_music_folder(self) -> None:
        if self._panel is not None:
            self._panel.hide()
        folder = QFileDialog.getExistingDirectory(self, "Choose your music folder", self.music_folder() or str(Path.home() / "Music"))
        if not folder:
            return
        if not list_music_files(folder):
            QMessageBox.information(self, "No songs found", "That folder has no MP3, M4A, WAV, FLAC or OGG files.")
            return
        self.set_music_folder(folder)
        self.play_music_folder()

    def play_music_folder(self) -> None:
        folder = self.music_folder()
        if not folder:
            self.choose_music_folder()
            return
        self.player.play_folder(folder, shuffle=True)
        if self._panel is not None:
            self._panel.refresh()

    # ─── Opening external apps ─────────────────────────────────────────────

    def open_source(self, app_uri: Optional[str], web_url: str) -> None:
        if app_uri and QDesktopServices.openUrl(QUrl(app_uri)):
            return
        QDesktopServices.openUrl(QUrl(web_url))

    def open_link(self, url: str) -> None:
        app_uri = spotify_app_uri(url)
        if app_uri and QDesktopServices.openUrl(QUrl(app_uri)):
            return
        QDesktopServices.openUrl(QUrl(url))

    # ─── Transport: Notch's own player first, else system media keys ───────

    def _toggle(self) -> None:
        if self.player.mode != "idle":
            self.player.toggle_pause()
        else:
            play_pause()
            QTimer.singleShot(700, self._refresh_now_playing)

    def _next(self) -> None:
        if self.player.mode != "idle":
            self.player.next()
        else:
            next_track()
            QTimer.singleShot(700, self._refresh_now_playing)

    def _prev(self) -> None:
        if self.player.mode != "idle":
            self.player.previous()
        else:
            previous_track()
            QTimer.singleShot(700, self._refresh_now_playing)

    # ─── Now playing ────────────────────────────────────────────────────────

    def _ensure_engine(self) -> None:
        if self._engine is not None or os.environ.get("DW_TEST_MODE") == "1":
            return
        try:
            from tracker.media import MediaDetectionEngine

            self._engine = MediaDetectionEngine(poll_interval=3.0)
            self._engine.start()
        except Exception:
            self._engine = None

    def _refresh_now_playing(self) -> None:
        text = ""
        playing = False
        if self.player.mode != "idle" or self.player.loading:
            text = self.player.now_playing() or (SOUNDS[self.player.loading][0] + "…" if self.player.loading else "")
            playing = self.player.is_playing
        else:
            info = self._engine.current if self._engine is not None else None
            if info is not None and info.is_playing and "notch" not in (info.app_name or "").lower():
                title = (info.title or "").strip()
                text = f"{title} · {info.source_label}" if title else info.source_label
                playing = True
        label = text or "Focus sounds"
        self._menu_btn.setText(self._menu_btn.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, 190))
        self._menu_btn.setToolTip(text or "Rain, ocean, brown noise, your music folder or Spotify")
        self._now_lbl.setText(text)
        self._play_btn.setIcon(get_icon("pause" if playing else "play", "text_sub", 14))
        if self._panel is not None and self._panel.isVisible():
            self._panel.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._ensure_engine()
        self._poll.start()
        self._refresh_now_playing()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._poll.stop()

    def shutdown(self) -> None:
        self._poll.stop()
        self.player.stop()
        if self._panel is not None:
            self._panel.hide()
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
            self._engine = None

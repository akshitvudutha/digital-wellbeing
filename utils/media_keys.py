"""Send global media-key presses (play/pause, next, previous) on Windows.

Spotify, YouTube Music in Chrome/Edge/Brave and most players listen to these keys,
so the study workspace can control music without the student switching windows.
"""
from __future__ import annotations

import sys
from urllib.parse import urlparse

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002


def _press(vk: int) -> bool:
    if sys.platform != "win32":
        return False
    from core.safe_mode import destructive_actions_blocked

    if destructive_actions_blocked(f"media key 0x{vk:02X}"):
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.keybd_event(vk, 0, _KEYEVENTF_EXTENDEDKEY, 0)
        user32.keybd_event(vk, 0, _KEYEVENTF_EXTENDEDKEY | _KEYEVENTF_KEYUP, 0)
        return True
    except Exception:
        return False


def play_pause() -> bool:
    return _press(VK_MEDIA_PLAY_PAUSE)


def next_track() -> bool:
    return _press(VK_MEDIA_NEXT_TRACK)


def previous_track() -> bool:
    return _press(VK_MEDIA_PREV_TRACK)


_MUSIC_HOSTS = (
    "open.spotify.com",
    "spotify.com",
    "music.youtube.com",
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "music.apple.com",
    "soundcloud.com",
    "jiosaavn.com",
    "www.jiosaavn.com",
    "gaana.com",
    "music.amazon.in",
    "music.amazon.com",
)


def normalize_music_link(raw: str) -> str | None:
    """Validate a user-supplied playlist link. Returns a clean URL/URI or None."""
    text = (raw or "").strip()
    if not text:
        return None
    if text.lower().startswith("spotify:"):
        return text
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        return None
    host = parsed.netloc.lower().split(":")[0]
    if not any(host == h or host.endswith("." + h) for h in _MUSIC_HOSTS):
        return None
    return parsed._replace(scheme="https").geturl()


def spotify_app_uri(url: str) -> str | None:
    """open.spotify.com/playlist/ID?si=… → spotify:playlist:ID (opens the desktop app)."""
    if url.lower().startswith("spotify:"):
        return url
    parsed = urlparse(url)
    if not parsed.netloc.lower().endswith("spotify.com"):
        return None
    parts = [p for p in parsed.path.split("/") if p and not p.startswith("intl-")]
    if len(parts) >= 2 and parts[0] in ("playlist", "album", "track", "artist", "show", "episode"):
        return f"spotify:{parts[0]}:{parts[1]}"
    return None

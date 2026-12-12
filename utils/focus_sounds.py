"""Offline focus sounds (rain, ocean, fireplace, brown/pink/white noise) and a small player.

Sounds are synthesised with numpy in the frequency domain. FFT-shaped noise is
circular, and every envelope/event is placed modulo the loop length, so each
buffer loops with no audible seam and no audio files need to ship with Notch.

``FocusSoundPlayer`` plays either a generated sound (looping, via QAudioSink) or
the student's own music folder (via QMediaPlayer), with one volume control.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np
from PySide6.QtCore import QByteArray, QIODevice, QObject, QUrl, Signal

SAMPLE_RATE = 44100
LOOP_SECONDS = 24
MUSIC_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma"}

# key: (label, icon, short description)
SOUNDS: Dict[str, tuple[str, str, str]] = {
    "rain": ("Rain", "cloud_rain", "Steady rain on a window"),
    "ocean": ("Ocean", "waves", "Slow waves rolling in"),
    "fireplace": ("Fireplace", "flame", "Low crackling fire"),
    "brown": ("Brown noise", "wind", "Deep, soft rumble — great for focus"),
    "pink": ("Pink noise", "sliders", "Balanced, like a fan"),
    "white": ("White noise", "radio", "Bright static, masks chatter"),
}


# ─── Synthesis ───────────────────────────────────────────────────────────────

def _shaped_noise(n: int, rng: np.random.Generator, shape: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    spec = np.fft.rfft(rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, d=1.0 / SAMPLE_RATE)
    spec *= shape(np.maximum(freqs, 1.0))
    spec[0] = 0.0
    out = np.fft.irfft(spec, n)
    return out / (np.max(np.abs(out)) + 1e-9)


def _bandpass(lo: float, hi: float, tilt: float = 0.0) -> Callable[[np.ndarray], np.ndarray]:
    def shape(f: np.ndarray) -> np.ndarray:
        low = 1.0 / (1.0 + (lo / f) ** 4)
        high = 1.0 / (1.0 + (f / hi) ** 4)
        return low * high * (f ** tilt)
    return shape


def _place_events(n: int, rng: np.random.Generator, count: int, make_event, buf: np.ndarray) -> None:
    for _ in range(count):
        ev = make_event()
        start = int(rng.integers(0, n))
        idx = (start + np.arange(len(ev))) % n  # wrap around → seamless loop
        buf[idx] += ev


def _channel(kind: str, n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / SAMPLE_RATE
    if kind == "white":
        return _shaped_noise(n, rng, _bandpass(30, 14000)) * 0.55
    if kind == "pink":
        return _shaped_noise(n, rng, lambda f: _bandpass(25, 12000)(f) / np.sqrt(f)) * 0.75
    if kind == "brown":
        return _shaped_noise(n, rng, lambda f: _bandpass(20, 6000)(f) / f) * 0.9
    if kind == "rain":
        bed = _shaped_noise(n, rng, _bandpass(400, 9000, tilt=-0.35)) * 0.5
        hiss = _shaped_noise(n, rng, _bandpass(2500, 12000)) * 0.12
        drops = np.zeros(n)

        def drop():
            length = int(SAMPLE_RATE * rng.uniform(0.004, 0.02))
            env = np.exp(-np.linspace(0, rng.uniform(5, 9), length))
            return rng.standard_normal(length) * env * rng.uniform(0.05, 0.35)

        _place_events(n, rng, int(LOOP_SECONDS * 55), drop, drops)
        drops = np.fft.irfft(np.fft.rfft(drops) * _bandpass(1500, 11000)(np.maximum(np.fft.rfftfreq(n, 1 / SAMPLE_RATE), 1)), n)
        return bed + hiss + drops
    if kind == "ocean":
        base = _shaped_noise(n, rng, lambda f: _bandpass(60, 5000)(f) / np.sqrt(f))
        # Waves: 3 per loop, so the envelope period divides the loop length.
        phase = rng.uniform(0, 2 * np.pi)
        swell = 0.5 - 0.5 * np.cos(2 * np.pi * t * 3 / LOOP_SECONDS + phase)
        env = 0.15 + 0.85 * swell ** 1.6
        foam = _shaped_noise(n, rng, _bandpass(2000, 9000)) * (swell ** 4) * 0.25
        return base * env * 0.9 + foam
    if kind == "fireplace":
        rumble = _shaped_noise(n, rng, lambda f: _bandpass(30, 900)(f) / f) * 0.6
        crackle = np.zeros(n)

        def crack():
            length = int(SAMPLE_RATE * rng.uniform(0.002, 0.012))
            env = np.exp(-np.linspace(0, 6, length))
            return rng.standard_normal(length) * env * rng.uniform(0.2, 0.9)

        _place_events(n, rng, int(LOOP_SECONDS * 9), crack, crackle)
        crackle = np.fft.irfft(
            np.fft.rfft(crackle) * _bandpass(900, 8000)(np.maximum(np.fft.rfftfreq(n, 1 / SAMPLE_RATE), 1)), n
        )
        hiss = _shaped_noise(n, rng, _bandpass(3000, 10000)) * 0.04
        return rumble + crackle + hiss
    raise ValueError(f"Unknown sound: {kind}")


def generate_sound(kind: str, seconds: int = LOOP_SECONDS, seed: Optional[int] = None) -> bytes:
    """Interleaved stereo int16 PCM at SAMPLE_RATE that loops seamlessly."""
    if kind not in SOUNDS:
        raise ValueError(f"Unknown sound: {kind}")
    n = int(SAMPLE_RATE * seconds)
    rng = np.random.default_rng(seed if seed is not None else random.randrange(1 << 30))
    left = _channel(kind, n, rng)
    right = _channel(kind, n, rng)
    # Keep some correlation so it sounds like one space, not two random sources.
    mix_l, mix_r = 0.75 * left + 0.25 * right, 0.25 * left + 0.75 * right
    stereo = np.stack([mix_l, mix_r], axis=1)
    peak = np.max(np.abs(stereo)) + 1e-9
    stereo = stereo / peak * 0.6  # headroom; volume is applied by the sink
    return (stereo * 32767).astype("<i2").tobytes()


def list_music_files(folder: str | Path) -> List[Path]:
    root = Path(folder)
    if not root.is_dir():
        return []
    files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in MUSIC_EXTENSIONS]
    return sorted(files)[:2000]


# ─── Playback ────────────────────────────────────────────────────────────────

class _LoopDevice(QIODevice):
    """Endless read-only stream over a PCM buffer."""

    def __init__(self, pcm: bytes, parent=None) -> None:
        super().__init__(parent)
        self._data = pcm
        self._pos = 0

    def isSequential(self) -> bool:
        return True

    def bytesAvailable(self) -> int:
        return len(self._data) + super().bytesAvailable()

    def readData(self, maxlen: int):
        if not self._data:
            return bytes()
        maxlen = int(maxlen) - (int(maxlen) % 4)  # whole stereo frames
        out = bytearray()
        while len(out) < maxlen:
            chunk = self._data[self._pos:self._pos + (maxlen - len(out))]
            out += chunk
            self._pos = (self._pos + len(chunk)) % len(self._data)
        return bytes(out)

    def writeData(self, data) -> int:
        return -1


class FocusSoundPlayer(QObject):
    """Plays a generated focus sound or the student's music folder."""

    state_changed = Signal()
    _generated = Signal(str, bytes)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._generated.connect(self._on_generated)
        self._pending: Optional[str] = None
        self._volume = 0.5
        self._sink = None
        self._device: Optional[_LoopDevice] = None
        self._cache: Dict[str, bytes] = {}
        self._sound: Optional[str] = None
        self._paused = False

        self._media = None
        self._audio_out = None
        self._tracks: List[Path] = []
        self._track_idx = -1
        self._folder: Optional[Path] = None

    # ── state ────────────────────────────────────────────────────────────
    @property
    def current_sound(self) -> Optional[str]:
        return self._sound

    @property
    def mode(self) -> str:
        if self._sound:
            return "sound"
        if self._track_idx >= 0 and self._media is not None:
            return "music"
        return "idle"

    @property
    def is_playing(self) -> bool:
        return self.mode != "idle" and not self._paused

    def now_playing(self) -> str:
        if self._sound:
            return SOUNDS[self._sound][0]
        if self.mode == "music" and 0 <= self._track_idx < len(self._tracks):
            return self._tracks[self._track_idx].stem
        return ""

    def volume(self) -> float:
        return self._volume

    def set_volume(self, value: float) -> None:
        self._volume = max(0.0, min(1.0, float(value)))
        if self._sink is not None:
            self._sink.setVolume(self._volume)
        if self._audio_out is not None:
            self._audio_out.setVolume(self._volume)

    # ── generated sounds ─────────────────────────────────────────────────
    @property
    def loading(self) -> Optional[str]:
        return self._pending

    def play_sound(self, kind: str, blocking: bool = False) -> bool:
        """Start a sound. Generation (~0.5 s) runs off the UI thread unless ``blocking``."""
        if kind not in SOUNDS:
            return False
        self.stop()
        pcm = self._cache.get(kind)
        if pcm is None and not blocking:
            import threading

            self._pending = kind
            self.state_changed.emit()
            threading.Thread(
                target=lambda: self._generated.emit(kind, generate_sound(kind)),
                name="FocusSoundGen", daemon=True,
            ).start()
            return True
        if pcm is None:
            pcm = generate_sound(kind)
            self._cache[kind] = pcm
        return self._start_pcm(kind, pcm)

    def _on_generated(self, kind: str, pcm: bytes) -> None:
        self._cache[kind] = pcm
        if self._pending == kind:
            self._pending = None
            self._start_pcm(kind, pcm)

    def _start_pcm(self, kind: str, pcm: bytes) -> bool:
        from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices

        fmt = QAudioFormat()
        fmt.setSampleRate(SAMPLE_RATE)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        dev = QMediaDevices.defaultAudioOutput()
        if dev.isNull():
            return False
        self._sink = QAudioSink(dev, fmt, self)
        self._sink.setBufferSize(SAMPLE_RATE * 4 // 2)  # ~0.5 s
        self._sink.setVolume(self._volume)
        self._device = _LoopDevice(pcm, self)
        self._device.open(QIODevice.OpenModeFlag.ReadOnly)
        self._sink.start(self._device)
        self._sound = kind
        self._paused = False
        self.state_changed.emit()
        return self._sink.error() == QAudio.Error.NoError

    # ── music folder ─────────────────────────────────────────────────────
    def play_folder(self, folder: str | Path, shuffle: bool = True) -> int:
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        tracks = list_music_files(folder)
        if not tracks:
            return 0
        self.stop()
        if shuffle:
            random.shuffle(tracks)
        self._tracks = tracks
        self._folder = Path(folder)
        if self._media is None:
            self._media = QMediaPlayer(self)
            self._audio_out = QAudioOutput(self)
            self._media.setAudioOutput(self._audio_out)
            self._media.mediaStatusChanged.connect(self._on_media_status)
        self._audio_out.setVolume(self._volume)
        self._play_track(0)
        return len(tracks)

    def _play_track(self, idx: int) -> None:
        if not self._tracks or self._media is None:
            return
        self._track_idx = idx % len(self._tracks)
        self._media.setSource(QUrl.fromLocalFile(str(self._tracks[self._track_idx])))
        self._media.play()
        self._paused = False
        self.state_changed.emit()

    def _on_media_status(self, status) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.mode == "music":
            self._play_track(self._track_idx + 1)
        elif status == QMediaPlayer.MediaStatus.InvalidMedia and self.mode == "music":
            self._play_track(self._track_idx + 1)

    # ── transport ────────────────────────────────────────────────────────
    def toggle_pause(self) -> None:
        if self._sound and self._sink is not None:
            if self._paused:
                self._sink.resume()
            else:
                self._sink.suspend()
            self._paused = not self._paused
        elif self.mode == "music":
            if self._paused:
                self._media.play()
            else:
                self._media.pause()
            self._paused = not self._paused
        self.state_changed.emit()

    def next(self) -> None:
        if self.mode == "music":
            self._play_track(self._track_idx + 1)
        elif self._sound:
            keys = list(SOUNDS)
            self.play_sound(keys[(keys.index(self._sound) + 1) % len(keys)])

    def previous(self) -> None:
        if self.mode == "music":
            self._play_track(self._track_idx - 1)
        elif self._sound:
            keys = list(SOUNDS)
            self.play_sound(keys[(keys.index(self._sound) - 1) % len(keys)])

    def stop(self) -> None:
        if self._sink is not None:
            self._sink.stop()
            self._sink.deleteLater()
            self._sink = None
        if self._device is not None:
            self._device.close()
            self._device = None
        if self._media is not None:
            self._media.stop()
        self._sound = None
        self._pending = None
        self._track_idx = -1
        self._paused = False
        self.state_changed.emit()

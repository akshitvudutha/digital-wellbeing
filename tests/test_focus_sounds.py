"""Offline focus sounds: generation, seamless looping and the music-folder scan."""
from pathlib import Path

import numpy as np

from utils.focus_sounds import SAMPLE_RATE, SOUNDS, _LoopDevice, generate_sound, list_music_files


def test_every_sound_generates_stereo_pcm_with_headroom():
    for key in SOUNDS:
        pcm = generate_sound(key, seconds=2, seed=7)
        a = np.frombuffer(pcm, "<i2").reshape(-1, 2)
        assert len(a) == SAMPLE_RATE * 2
        assert 300 < a.std() < 12000, key           # audible, not clipping
        assert np.abs(a).max() < 32000, key


def test_loop_device_wraps_without_gaps():
    pcm = bytes(range(8)) * 4  # 32 bytes = 8 stereo frames
    dev = _LoopDevice(pcm)
    first = dev.readData(24)
    second = dev.readData(24)
    assert len(first) == 24 and len(second) == 24
    assert (first + second) == (pcm + pcm)[:48]


def test_music_folder_lists_audio_files_only(tmp_path: Path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.flac").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    names = sorted(p.name for p in list_music_files(tmp_path))
    assert names == ["a.mp3", "b.flac"]
    assert list_music_files(tmp_path / "missing") == []

"""Render the Notch release video: narrated scenes over real screenshots, original music.

Usage:
    python scripts/media/render_update_video.py [--voice expr-voice-4-m] [--out scratch/media/notch-3.8]

Narration comes from the local VoiceStudio HTTP API (KittenTTS engine); music is
synthesised here with numpy, so the video has no third-party audio. Frames are
drawn with Pillow and piped to the ffmpeg binary bundled with imageio-ffmpeg.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import random
import subprocess
import sys
import urllib.request
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "website" / "public" / "images" / "app"
LOGO = ROOT / "website" / "public" / "notch-logo.png"
W, H, FPS = 1920, 1080, 30
SR = 24000
BG = (11, 11, 13)
GREEN = (52, 211, 153)
FONT_DIR = Path("C:/Windows/Fonts")


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


F_BOLD = lambda s: font("segoeuib.ttf", s)       # noqa: E731
F_SEMI = lambda s: font("seguisb.ttf", s)        # noqa: E731
F_REG = lambda s: font("segoeui.ttf", s)         # noqa: E731


@dataclass
class Scene:
    key: str
    narration: str
    label: str = ""
    title: str = ""
    sub: str = ""
    shot: str = ""
    kind: str = "shot"  # "intro" | "shot" | "outro"


SCENES = [
    Scene("intro", "Notch three point eight is here. Study more. Scroll less.", kind="intro"),
    Scene(
        "detect",
        "Upload a question bank or lab manual, and Notch finds every question for you, each one linked to its page. "
        "The PDF reader is sharp and easy to read, even in dark mode.",
        "NEW · QUESTION DETECTION", "Upload a PDF. Get a practice list.",
        "Every numbered question, found and linked to its page", "pdf-reader-dark.png",
    ),
    Scene(
        "solve",
        "Every question gets its own space. Save each attempt, write down the error you hit and how you fixed it, "
        "then mark the version that works as final.",
        "NEW · SOLVE", "Every attempt. Every error. Every fix.",
        "Compile error, crashed, wrong output or works, for each try", "solve-dark.png",
    ),
    Scene(
        "rough",
        "Work it out in the rough book, right next to the question. Pen, eraser, shapes and maths, saved automatically.",
        "ROUGH BOOK", "Scribble it out, right beside the question.",
        "A page for every question, growing as you write", "rough-book-dark.png",
    ),
    Scene(
        "sounds",
        "Need to focus? Turn on rain or brown noise right inside Notch. No YouTube, so no distractions.",
        "NEW · FOCUS SOUNDS", "Rain on. Feed off.",
        "Rain, ocean, fireplace and noise, offline inside Notch", "focus-sounds-dark.png",
    ),
    Scene(
        "library",
        "And the new Library keeps your important files, like a G S o C proposal, and finds them by the words inside.",
        "NEW · LIBRARY", "Important files, found by what's inside.",
        "Collections, tags, notes and full-text search", "library-dark.png",
    ),
    Scene(
        "outro",
        "Already using Notch? It will offer the update automatically. New here? Download it free from notch one dot vercel dot app.",
        kind="outro",
    ),
]


# ─── Narration ────────────────────────────────────────────────────────────────

def tts(text: str, voice: str, out: Path) -> np.ndarray:
    if not out.exists():
        boundary = uuid.uuid4().hex
        fields = {"text": text, "engine": "kittentts", "preset_voice": voice, "speed": "0.95"}
        body = b"".join(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
            for k, v in fields.items()
        ) + f"--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            "http://127.0.0.1:3900/generate", data=body, method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urllib.request.urlopen(req, timeout=900) as r:
            out.write_bytes(r.read())
    with wave.open(str(out)) as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype="<i2" if sw == 2 else "<i4").astype(np.float32)
    a /= 32768.0 if sw == 2 else 2147483648.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        idx = np.linspace(0, len(a) - 1, int(len(a) * SR / sr))
        a = np.interp(idx, np.arange(len(a)), a).astype(np.float32)
    # trim leading/trailing silence
    env = np.abs(a) > 0.01
    if env.any():
        first, last = np.argmax(env), len(env) - np.argmax(env[::-1])
        a = a[max(0, first - int(0.05 * SR)): min(len(a), last + int(0.12 * SR))]
    peak = np.max(np.abs(a)) + 1e-9
    return a / peak * 0.9


# ─── Music (original, synthesised) ───────────────────────────────────────────

def music(seconds: float) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float64)
    # Am – F – C – G, 4 s per chord, warm pads + soft arpeggio
    chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]
    hz = lambda m: 440.0 * 2 ** ((m - 69) / 12)  # noqa: E731
    bar = 4.0
    rnd = random.Random(4)
    for i in range(int(math.ceil(seconds / bar))):
        start = int(i * bar * SR)
        length = min(int((bar + 1.5) * SR), n - start)
        if length <= 0:
            break
        tt = np.arange(length) / SR
        env = np.minimum(1, tt / 1.2) * np.minimum(1, np.maximum(0, (bar + 1.5 - tt) / 1.5))
        chord = chords[i % 4]
        pad = np.zeros(length)
        for m in chord + [chord[0] - 12]:
            f = hz(m)
            for det in (-0.12, 0.0, 0.12):
                pad += np.sin(2 * np.pi * (f * (1 + det / 100)) * tt + rnd.random() * 6.28)
                pad += 0.25 * np.sin(2 * np.pi * 2 * f * tt)
        out[start:start + length] += 0.035 * pad * env
        # arpeggio: 8 soft plucks per bar
        for k in range(8):
            ps = start + int(k * bar / 8 * SR)
            pl = min(int(0.9 * SR), n - ps)
            if pl <= 0:
                continue
            pt = np.arange(pl) / SR
            note = chord[k % 3] + 12 * (1 if k % 4 == 3 else 0) + 12
            pluck = np.sin(2 * np.pi * hz(note) * pt) * np.exp(-pt * 5.5)
            out[ps:ps + pl] += 0.05 * pluck
    # gentle low-pass + simple echo
    kernel = np.ones(24) / 24
    out = np.convolve(out, kernel, mode="same")
    d = int(0.33 * SR)
    echo = np.zeros_like(out)
    echo[d:] = out[:-d] * 0.35
    out += echo
    fade = int(2.0 * SR)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return (out / (np.max(np.abs(out)) + 1e-9) * 0.9).astype(np.float32)


# ─── Visuals ──────────────────────────────────────────────────────────────────

def rounded(img: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1], radius, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def background() -> Image.Image:
    bg = Image.new("RGB", (W, H), BG)
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(glow)
    d.ellipse([W * 0.15, H * 0.05, W * 0.85, H * 0.9], fill=(10, 60, 45))
    glow = glow.filter(ImageFilter.GaussianBlur(220))
    bg = Image.blend(bg, glow, 0.35)
    rnd = random.Random(2)
    dd = ImageDraw.Draw(bg)
    for _ in range(420):
        x, y = rnd.random() * W, rnd.random() * H
        a = rnd.randint(30, 110)
        r = 1 if rnd.random() < 0.9 else 2
        dd.ellipse([x, y, x + r, y + r], fill=(a, a, a))
    return bg


def pine(x, base, h, rnd):
    w = h * (0.34 + rnd.random() * 0.1)
    tiers = 7 + int(rnd.random() * 4)
    right, left = [], []
    for i in range(1, tiers + 1):
        t = i / tiers
        y = base - h + h * 0.92 * t
        half = (w / 2) * (0.25 + 0.75 * t) * (0.9 + rnd.random() * 0.25)
        right += [(x + half, y), (x + half * 0.45, y - h * 0.02)]
        left = [(x - half * 0.45, y - h * 0.02), (x - half, y)] + left
    return [(x, base - h)] + right + [(x + w * 0.04, base), (x - w * 0.04, base)] + left


def forest_scene() -> Image.Image:
    """The website's night forest + cabin, drawn at 2x then downsampled."""
    S = 2
    img = Image.new("RGB", (W * S, H * S), BG)
    d = ImageDraw.Draw(img)
    rnd = random.Random(7)
    for _ in range(900):
        x, y = rnd.random() * W * S, rnd.random() * H * 0.75 * S
        a = rnd.randint(40, 170)
        r = S if rnd.random() < 0.93 else 2 * S
        d.ellipse([x, y, x + r, y + r], fill=(a, a, a))
    sx = W * S / 1600
    sy = H * S / 900

    def forest(seed, n, x0, x1, base, amp, f, hmin, hmax, color):
        r = random.Random(seed)
        for i in range(n):
            x = x0 + (x1 - x0) * (i / n) + (r.random() - 0.5) * ((x1 - x0) / n)
            b = base + amp * math.sin(x / f)
            pts = pine(x, b, hmin + r.random() * (hmax - hmin), r)
            d.polygon([(px * sx, py * sy) for px, py in pts], fill=color)

    forest(3, 110, -40, 1640, 782, 10, 210, 32, 64, (23, 34, 31))
    glow = Image.new("RGB", img.size, (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = 800 * sx, 830 * sy
    gd.ellipse([cx - 260 * S, cy - 200 * S, cx + 260 * S, cy + 140 * S], fill=(120, 80, 10))
    glow = glow.filter(ImageFilter.GaussianBlur(90 * S))
    img = Image.fromarray(np.clip(np.asarray(img, np.int16) + np.asarray(glow, np.int16) // 2, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    forest(7, 64, -40, 1640, 838, 8, 260, 46, 92, (14, 21, 19))
    # cabin
    k = 1.35 * sx
    ox, oy = 800 * sx, 858 * sy
    P = lambda pts: [(ox + x * k, oy + y * k) for x, y in pts]  # noqa: E731
    d.polygon(P([(-46, 0), (-46, -38), (0, -72), (46, -38), (46, 0)]), fill=(12, 16, 15))
    d.rectangle(P([(20, -82), (30, -56)]), fill=(12, 16, 15))
    d.rectangle(P([(-24, -30), (-6, -14)]), fill=(251, 191, 36))
    forest(11, 8, -60, 300, 905, 0, 1, 300, 560, (7, 9, 10))
    forest(13, 7, 1320, 1660, 905, 0, 1, 280, 540, (7, 9, 10))
    d.rectangle([0, 872 * sy, W * S, H * S], fill=(7, 9, 10))
    return img.resize((W, H), Image.LANCZOS)


def draw_centered(d: ImageDraw.ImageDraw, y: int, text: str, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def caption_card(base: Image.Image, label: str, title: str, sub: str, alpha: float) -> None:
    card_w, card_h = 1040, 150
    x0, y0 = (W - card_w) // 2, H - card_h - 46
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([x0, y0, x0 + card_w, y0 + card_h], 22, fill=(14, 16, 19, int(235 * alpha)),
                        outline=(255, 255, 255, int(40 * alpha)), width=2)
    lf = F_SEMI(20)
    lw = d.textlength(label, font=lf)
    d.rounded_rectangle([x0 + 34, y0 + 24, x0 + 34 + lw + 28, y0 + 58], 17, fill=(16, 185, 129, int(45 * alpha)))
    d.text((x0 + 48, y0 + 28), label, font=lf, fill=(110, 231, 183, int(255 * alpha)))
    d.text((x0 + 34, y0 + 68), title, font=F_BOLD(36), fill=(255, 255, 255, int(255 * alpha)))
    d.text((x0 + 36, y0 + 114), sub, font=F_REG(20), fill=(255, 255, 255, int(150 * alpha)))
    base.alpha_composite(layer)


def brand(base: Image.Image, logo: Image.Image) -> None:
    base.alpha_composite(logo, (48, 40))
    d = ImageDraw.Draw(base)
    d.text((104, 44), "Notch 3.8", font=F_SEMI(26), fill=(255, 255, 255, 220))


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def render(voice: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    print("narration…")
    voices = []
    for s in SCENES:
        a = tts(s.narration, voice, out_dir / f"vo_{s.key}_{voice}.wav")
        voices.append(a)
        print(f"  {s.key}: {len(a) / SR:.1f}s")

    pad_in, pad_out = 0.6, 0.9
    durs = [max(4.0, pad_in + len(a) / SR + pad_out) for a in voices]
    durs[0] += 0.8
    durs[-1] += 1.6
    total = sum(durs)
    starts = np.cumsum([0] + durs[:-1])

    print(f"audio… total {total:.1f}s")
    n = int(total * SR) + SR
    vo = np.zeros(n, dtype=np.float32)
    for a, st in zip(voices, starts):
        i = int((st + pad_in) * SR)
        vo[i:i + len(a)] += a
    mus = music(n / SR)
    env = np.convolve((np.abs(vo) > 0.02).astype(np.float32), np.ones(int(0.4 * SR)) / (0.4 * SR), mode="same")
    duck = 1 - 0.6 * np.clip(env * 3, 0, 1)
    mix = vo * 0.95 + mus * 0.22 * duck
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.92
    wav_path = out_dir / "mix.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype("<i2").tobytes())

    print("visuals…")
    bg = background().convert("RGBA")
    forest_img = forest_scene().convert("RGBA")
    logo = Image.open(LOGO).convert("RGBA").resize((44, 44), Image.LANCZOS)
    shots = {}
    for s in SCENES:
        if s.kind != "shot":
            continue
        im = Image.open(SHOTS / s.shot).convert("RGB")
        max_w, max_h = 1500, 760
        scale = min(max_w / im.width, max_h / im.height)
        base_size = (int(im.width * scale), int(im.height * scale))
        big = im.resize((int(base_size[0] * 1.08), int(base_size[1] * 1.08)), Image.LANCZOS)
        shots[s.key] = (big, base_size)

    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    out_mp4 = out_dir / "Notch-3.8-update.mp4"
    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(wav_path),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frames = int(total * FPS)
    for fi in range(frames):
        t = fi / FPS
        si = int(np.searchsorted(starts, t, side="right") - 1)
        s, st, du = SCENES[si], starts[si], durs[si]
        lt = (t - st) / du
        fade = min(1.0, (t - st) / 0.45, (st + du - t) / 0.45) if si not in (0,) else min(1.0, (st + du - t) / 0.45)
        fade = max(0.0, fade)

        if s.kind in ("intro", "outro"):
            frame = forest_img.copy()
            d = ImageDraw.Draw(frame)
            a = ease((t - st) / 0.9) if s.kind == "intro" else ease((t - st) / 0.6)
            if s.kind == "intro":
                frame.alpha_composite(logo.resize((88, 88), Image.LANCZOS), ((W - 88) // 2, 190))
                draw_centered(d, 300, "Notch 3.8", F_SEMI(40), (255, 255, 255, int(200 * a)))
                draw_centered(d, 370, "Study more.", F_BOLD(120), (255, 255, 255, int(255 * a)))
                draw_centered(d, 500, "Scroll less.", F_BOLD(120), (52, 211, 153, int(255 * a)))
            else:
                draw_centered(d, 250, "Get Notch 3.8", F_BOLD(96), (255, 255, 255, int(255 * a)))
                draw_centered(d, 380, "notch1.vercel.app", F_SEMI(56), (52, 211, 153, int(255 * a)))
                draw_centered(d, 470, "Free for Windows 10 & 11 · Already installed? Notch updates itself.",
                              F_REG(30), (255, 255, 255, int(170 * a)))
        else:
            frame = bg.copy()
            big, (bw, bh) = shots[s.key]
            z = 1.0 + 0.06 * lt
            cw, ch = int(bw * z), int(bh * z)
            img = big.resize((cw, ch), Image.BILINEAR)
            img = img.crop(((cw - bw) // 2, (ch - bh) // 2, (cw - bw) // 2 + bw, (ch - bh) // 2 + bh))
            img = rounded(img, 18)
            rise = int(40 * (1 - ease((t - st) / 0.7)))
            x, y = (W - bw) // 2, 70 + (760 - bh) // 2 + rise
            shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle([x - 6, y + 14, x + bw + 6, y + bh + 26], 24, fill=(0, 0, 0, 160))
            frame.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
            frame.alpha_composite(img, (x, y))
            ImageDraw.Draw(frame).rounded_rectangle([x, y, x + bw, y + bh], 18, outline=(255, 255, 255, 30), width=2)
            caption_card(frame, s.label, s.title, s.sub, ease((t - st - 0.25) / 0.5))
            brand(frame, logo)

        rgb = frame.convert("RGB")
        if fade < 1.0:
            rgb = Image.blend(Image.new("RGB", (W, H), BG), rgb, fade)
        proc.stdin.write(rgb.tobytes())
        if fi % 150 == 0:
            print(f"  frame {fi}/{frames}")
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    (out_dir / "timeline.json").write_text(json.dumps(
        [{"scene": s.key, "start": float(st), "dur": d} for s, st, d in zip(SCENES, starts, durs)], indent=1))
    print("done:", out_mp4)
    return out_mp4


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="expr-voice-4-m")
    ap.add_argument("--out", default=str(ROOT / "scratch" / "media" / "notch-3.8"))
    args = ap.parse_args()
    render(args.voice, Path(args.out))

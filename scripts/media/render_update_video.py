"""Render the Notch release video: narrated, edited-feeling scenes over real screenshots.

Usage:
    python scripts/media/render_update_video.py [--voice "Demo Voice"] [--out scratch/media/notch-3.8]

- Narration: local VoiceStudio (OmniVoice) through its CLI, using a saved voice.
- Music: original, synthesised here with numpy (pads, plucks, soft kick + hats).
- Visuals: Pillow frames with a virtual camera that pushes in on details, an
  animated cursor with click ripples, self-drawing highlight boxes, kinetic
  captions, whip-pan transitions with motion blur, grain and vignette.
  Encoded with the ffmpeg bundled in imageio-ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "website" / "public" / "images" / "app"
LOGO = ROOT / "website" / "public" / "notch-logo.png"
VOICESTUDIO = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "VoiceStudio" / "resources" / "cli" / "voicestudio.exe"
W, H, FPS = 1920, 1080, 30
SR = 24000
BG = (11, 11, 13)
FONT_DIR = Path("C:/Windows/Fonts")


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def ease_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ease_io(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


# ─── Scene description ───────────────────────────────────────────────────────

@dataclass
class Key:
    """Camera keyframe at fraction `at` of the scene: centre (cx, cy) and zoom."""
    at: float
    cx: float = 0.5
    cy: float = 0.5
    z: float = 1.0


@dataclass
class Click:
    at: float
    x: float
    y: float


@dataclass
class Box:
    start: float
    end: float
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class Scene:
    key: str
    narration: str
    label: str = ""
    title: str = ""
    shot: str = ""
    kind: str = "shot"
    cam: list[Key] = field(default_factory=list)
    clicks: list[Click] = field(default_factory=list)
    boxes: list[Box] = field(default_factory=list)


SCENES = [
    Scene("intro", "Notch three point eight is here. Study more... and scroll less.", kind="intro"),
    Scene(
        "detect",
        "Upload a question bank or a lab manual, and Notch finds every question for you, each one linked to its page. "
        "One click, and they're ready to practise.",
        "NEW · QUESTION DETECTION", "Upload a PDF. Get a practice list.", "pdf-reader-dark.png",
        cam=[Key(0, .5, .5, 1), Key(.22, .32, .30, 1.75), Key(.55, .32, .30, 1.75), Key(.78, .78, .33, 2.1), Key(1, .78, .33, 2.1)],
        clicks=[Click(.30, .072, .283), Click(.82, .905, .354)],
        boxes=[Box(.36, .7, .012, .322, .985, .385)],
    ),
    Scene(
        "solve",
        "Every question gets its own space. Save each attempt, write down the error you hit, and how you fixed it. "
        "Then mark the version that works as final.",
        "NEW · SOLVE", "Every attempt. Every error. Every fix.", "solve-dark.png",
        cam=[Key(0, .5, .5, 1), Key(.2, .38, .55, 1.9), Key(.5, .38, .55, 1.9), Key(.7, .84, .70, 2.0), Key(1, .84, .70, 2.0)],
        clicks=[Click(.27, .29, .53), Click(.45, .40, .53), Click(.78, .845, .62)],
        boxes=[Box(.74, .98, .712, .705, .978, .80)],
    ),
    Scene(
        "rough",
        "Need to work it out first? The rough book sits right next to the question. Pen, eraser, shapes and maths, saved as you go.",
        "ROUGH BOOK", "Scribble it out, right beside the question.", "rough-book-dark.png",
        cam=[Key(0, .5, .5, 1), Key(.18, .30, .55, 1.7), Key(.55, .30, .58, 1.7), Key(.8, .60, .57, 1.9), Key(1, .60, .57, 1.9)],
        clicks=[Click(.15, .158, .30), Click(.62, .21, .30)],
        boxes=[Box(.3, .58, .178, .475, .435, .77)],
    ),
    Scene(
        "sounds",
        "When it gets noisy, turn on rain or brown noise, right inside Notch. No YouTube... so no rabbit holes.",
        "NEW · FOCUS SOUNDS", "Rain on. Feed off.", "focus-sounds-dark.png",
        cam=[Key(0, .5, .5, 1), Key(.3, .5, .36, 1.35), Key(.7, .5, .36, 1.35), Key(1, .5, .5, 1.05)],
        clicks=[Click(.22, .19, .25), Click(.55, .19, .41)],
    ),
    Scene(
        "library",
        "And the new Library keeps your important files, like a Summer of Code proposal, and finds them by the words inside.",
        "NEW · LIBRARY", "Important files, found by what's inside.", "library-dark.png",
        cam=[Key(0, .5, .5, 1), Key(.2, .25, .32, 1.7), Key(.45, .25, .32, 1.7), Key(.75, .78, .45, 1.8), Key(1, .78, .45, 1.8)],
        clicks=[Click(.25, .06, .383), Click(.5, .375, .325), Click(.7, .705, .053)],
        boxes=[Box(.72, .98, .605, .47, .975, .62)],
    ),
    Scene(
        "outro",
        "Already using Notch? It'll offer the update by itself. New here? Get it free, at notch one dot vercel dot app.",
        kind="outro",
    ),
]


# ─── Audio ────────────────────────────────────────────────────────────────────

def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype={2: "<i2", 4: "<i4"}[sw]).astype(np.float32) / (2 ** (8 * sw - 1))
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        idx = np.linspace(0, len(a) - 1, int(len(a) * SR / sr))
        a = np.interp(idx, np.arange(len(a)), a).astype(np.float32)
    return a


def narrate(text: str, voice: str, out: Path) -> np.ndarray:
    if not out.exists():
        subprocess.run(
            [str(VOICESTUDIO), "speak", "--voice", voice, "-o", str(out), "--overwrite", text],
            check=True, capture_output=True, timeout=1800,
        )
    a = read_wav(out)
    on = np.abs(a) > 0.012
    if on.any():
        a = a[max(0, np.argmax(on) - int(.04 * SR)): len(on) - np.argmax(on[::-1]) + int(.15 * SR)]
    return a / (np.max(np.abs(a)) + 1e-9) * 0.9


def music(seconds: float) -> np.ndarray:
    n = int(seconds * SR)
    out = np.zeros(n)
    hz = lambda m: 440.0 * 2 ** ((m - 69) / 12)  # noqa: E731
    chords = [[57, 60, 64, 71], [53, 57, 60, 67], [48, 52, 55, 62], [55, 59, 62, 66]]
    bar = 4.0
    rnd = random.Random(4)
    for i in range(int(math.ceil(seconds / bar))):
        st = int(i * bar * SR)
        ln = min(int((bar + 1.5) * SR), n - st)
        if ln <= 0:
            break
        t = np.arange(ln) / SR
        env = np.minimum(1, t / 1.0) * np.clip((bar + 1.5 - t) / 1.5, 0, 1)
        ch = chords[i % 4]
        pad = sum(
            np.sin(2 * np.pi * hz(m) * (1 + d / 100) * t + rnd.random() * 6.28)
            for m in ch + [ch[0] - 12] for d in (-.15, 0, .15)
        )
        out[st:st + ln] += .03 * pad * env
        for k in range(8):  # plucks
            ps = st + int(k * bar / 8 * SR)
            pl = min(int(.8 * SR), n - ps)
            if pl > 0:
                pt = np.arange(pl) / SR
                note = ch[[0, 2, 1, 3][k % 4]] + 12
                out[ps:ps + pl] += .045 * np.sin(2 * np.pi * hz(note) * pt) * np.exp(-pt * 6)
    out = np.convolve(out, np.ones(20) / 20, mode="same")
    d = int(.375 * SR)
    out[d:] += out[:-d] * .3
    # soft drums from bar 2: kick on beats, hats on off-beats (120 bpm)
    beat = .5
    t0 = bar
    k = 0
    while t0 + k * beat < seconds - 2:
        ps = int((t0 + k * beat) * SR)
        if k % 2 == 0:
            ln = int(.35 * SR)
            pt = np.arange(min(ln, n - ps)) / SR
            f = 50 + 70 * np.exp(-pt * 25)
            out[ps:ps + len(pt)] += .22 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-pt * 9)
        else:
            ln = int(.06 * SR)
            pt = np.arange(min(ln, n - ps)) / SR
            noise = np.random.default_rng(k).standard_normal(len(pt))
            hp = noise - np.convolve(noise, np.ones(6) / 6, mode="same")
            out[ps:ps + len(pt)] += .05 * hp * np.exp(-pt * 70)
        k += 1
    fade = int(2 * SR)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return (out / (np.max(np.abs(out)) + 1e-9) * .9).astype(np.float32)


def whoosh(seconds: float = .5) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(1).standard_normal(n)
    sm = np.convolve(noise, np.ones(40) / 40, mode="same")
    env = np.sin(np.pi * t / seconds) ** 2
    return (sm * env * 2.2).astype(np.float32)


# ─── Visual building blocks ──────────────────────────────────────────────────

def pine(x, base, h, rnd):
    w = h * (.34 + rnd.random() * .1)
    tiers = 7 + int(rnd.random() * 4)
    right, left = [], []
    for i in range(1, tiers + 1):
        t = i / tiers
        y = base - h + h * .92 * t
        half = (w / 2) * (.25 + .75 * t) * (.9 + rnd.random() * .25)
        right += [(x + half, y), (x + half * .45, y - h * .02)]
        left = [(x - half * .45, y - h * .02), (x - half, y)] + left
    return [(x, base - h)] + right + [(x + w * .04, base), (x - w * .04, base)] + left


def forest_scene() -> tuple[Image.Image, tuple[float, float]]:
    """Night forest + cabin (matches the website). Returns image and window centre."""
    S = 2
    img = Image.new("RGB", (W * S, H * S), BG)
    d = ImageDraw.Draw(img)
    rnd = random.Random(7)
    for _ in range(1000):
        x, y = rnd.random() * W * S, rnd.random() * H * .78 * S
        a = rnd.randint(40, 170)
        r = S if rnd.random() < .93 else 2 * S
        d.ellipse([x, y, x + r, y + r], fill=(a, a, a))
    sx, sy = W * S / 1600, H * S / 900

    def forest(seed, n, x0, x1, base, amp, f, hmin, hmax, color):
        r = random.Random(seed)
        for i in range(n):
            x = x0 + (x1 - x0) * (i / n) + (r.random() - .5) * ((x1 - x0) / n)
            pts = pine(x, base + amp * math.sin(x / f), hmin + r.random() * (hmax - hmin), r)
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
    k = 1.35 * sx
    ox, oy = 800 * sx, 858 * sy
    P = lambda pts: [(ox + x * k, oy + y * k) for x, y in pts]  # noqa: E731
    d.polygon(P([(-46, 0), (-46, -38), (0, -72), (46, -38), (46, 0)]), fill=(12, 16, 15))
    d.rectangle(P([(20, -82), (30, -56)]), fill=(12, 16, 15))
    d.rectangle(P([(-24, -30), (-6, -14)]), fill=(251, 191, 36))
    forest(11, 8, -60, 300, 905, 0, 1, 300, 560, (7, 9, 10))
    forest(13, 7, 1320, 1660, 905, 0, 1, 280, 540, (7, 9, 10))
    d.rectangle([0, 872 * sy, W * S, H * S], fill=(7, 9, 10))
    win = (ox + (-15) * k, oy + (-22) * k)
    return img.resize((W, H), Image.LANCZOS), (win[0] / S, win[1] / S)


def make_cursor() -> Image.Image:
    c = Image.new("RGBA", (40, 48), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)
    pts = [(4, 2), (4, 34), (12, 26), (18, 40), (24, 37), (18, 24), (30, 24)]
    sh = Image.new("RGBA", c.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x + 2, y + 3) for x, y in pts], fill=(0, 0, 0, 140))
    c.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2)))
    d.polygon(pts, fill=(255, 255, 255, 255), outline=(10, 10, 10, 255))
    return c


def vignette() -> Image.Image:
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    a = np.clip((r - .75) / .6, 0, 1) ** 1.6 * 150
    im = np.zeros((H, W, 4), np.uint8)
    im[..., 3] = a.astype(np.uint8)
    return Image.fromarray(im, "RGBA")


def grain_frames(k: int = 6) -> list[Image.Image]:
    rng = np.random.default_rng(3)
    out = []
    for _ in range(k):
        g = rng.integers(0, 255, (H // 2, W // 2), dtype=np.uint8)
        im = np.zeros((H // 2, W // 2, 4), np.uint8)
        im[..., :3] = g[..., None]
        im[..., 3] = 10
        out.append(Image.fromarray(im, "RGBA").resize((W, H), Image.NEAREST))
    return out


def background() -> Image.Image:
    bg = Image.new("RGB", (W, H), BG)
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([W * .1, H * .05, W * .9, H * .95], fill=(8, 55, 42))
    bg = Image.blend(bg, glow.filter(ImageFilter.GaussianBlur(240)), .4)
    rnd = random.Random(2)
    d = ImageDraw.Draw(bg)
    for _ in range(500):
        x, y = rnd.random() * W, rnd.random() * H
        a = rnd.randint(25, 100)
        d.point((x, y), fill=(a, a, a))
    return bg.convert("RGBA")


F_BOLD = lambda s: font("segoeuib.ttf", s)  # noqa: E731
F_SEMI = lambda s: font("seguisb.ttf", s)  # noqa: E731
F_REG = lambda s: font("segoeui.ttf", s)  # noqa: E731


def kinetic_title(layer: Image.Image, x: int, y: int, text: str, f, t: float, color=(255, 255, 255)) -> None:
    """Words rise and fade in one after another."""
    d = ImageDraw.Draw(layer)
    cx = x
    for i, word in enumerate(text.split(" ")):
        p = ease_out((t - i * .07) / .35)
        if p > 0:
            d.text((cx, y + int(18 * (1 - p))), word, font=f, fill=color + (int(255 * p),))
        cx += int(d.textlength(word + " ", font=f))


def caption(frame: Image.Image, label: str, title: str, t: float, out_t: float) -> None:
    a = ease_out(t / .4) * (1 - ease_out(out_t / .3))
    if a <= 0:
        return
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cw, chh = 1080, 136
    x0, y0 = (W - cw) // 2, H - chh - 48 + int(30 * (1 - ease_out(t / .5)))
    d.rounded_rectangle([x0, y0, x0 + cw, y0 + chh], 24, fill=(12, 14, 17, int(232 * a)), outline=(255, 255, 255, int(38 * a)), width=2)
    lf = F_SEMI(19)
    lw = int(d.textlength(label, font=lf))
    pill = [x0 + 32, y0 + 22, x0 + 32 + lw + 30, y0 + 56]
    d.rounded_rectangle(pill, 17, fill=(16, 185, 129, int(48 * a)))
    d.text((x0 + 47, y0 + 26), label, font=lf, fill=(110, 231, 183, int(255 * a)))
    # light sweep across the pill
    sweep = (t - .5) / .7
    if 0 < sweep < 1:
        sx = pill[0] + (pill[2] - pill[0] + 80) * sweep - 40
        band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(band).polygon([(sx, pill[1]), (sx + 24, pill[1]), (sx + 8, pill[3]), (sx - 16, pill[3])], fill=(255, 255, 255, 90))
        band = band.filter(ImageFilter.GaussianBlur(4))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(pill, 17, fill=255)
        layer.alpha_composite(Image.composite(band, Image.new("RGBA", (W, H)), mask))
    tl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    kinetic_title(tl, x0 + 32, y0 + 66, title, F_BOLD(38), t - .2)
    if a < 1:
        tl.putalpha(tl.getchannel("A").point(lambda v: int(v * a)))
    layer.alpha_composite(tl)
    frame.alpha_composite(layer)


# ─── Camera over a screenshot ────────────────────────────────────────────────

class ShotView:
    """Renders a screenshot inside a fixed window with a moving camera."""

    def __init__(self, path: Path):
        self.src = Image.open(path).convert("RGB")
        sw, sh = self.src.size
        max_w, max_h = 1560, 800
        s = min(max_w / sw, max_h / sh)
        self.vw, self.vh = int(sw * s), int(sh * s)
        self.vx, self.vy = (W - self.vw) // 2, 64 + (max_h - self.vh) // 2
        self.mask = Image.new("L", (self.vw, self.vh), 0)
        ImageDraw.Draw(self.mask).rounded_rectangle([0, 0, self.vw - 1, self.vh - 1], 20, fill=255)
        sh_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh_img).rounded_rectangle([self.vx - 8, self.vy + 16, self.vx + self.vw + 8, self.vy + self.vh + 30], 26, fill=(0, 0, 0, 170))
        self.shadow = sh_img.filter(ImageFilter.GaussianBlur(22))
        # pre-scaled source at 2x view size keeps zoomed crops sharp and fast
        self.hi = self.src.resize((self.vw * 2, self.vh * 2), Image.LANCZOS)

    def camera(self, keys: list[Key], p: float) -> tuple[float, float, float]:
        if not keys:
            return .5, .5, 1.0
        for a, b in zip(keys, keys[1:]):
            if a.at <= p <= b.at:
                k = ease_io((p - a.at) / max(1e-6, b.at - a.at))
                return a.cx + (b.cx - a.cx) * k, a.cy + (b.cy - a.cy) * k, a.z + (b.z - a.z) * k
        last = keys[-1]
        return last.cx, last.cy, last.z

    def render(self, cam: tuple[float, float, float]) -> tuple[Image.Image, callable]:
        cx, cy, z = cam
        hw, hh = self.hi.size
        cw, ch = hw / z, hh / z
        x0 = min(max(cx * hw - cw / 2, 0), hw - cw)
        y0 = min(max(cy * hh - ch / 2, 0), hh - ch)
        crop = self.hi.resize((self.vw, self.vh), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))

        def to_screen(nx: float, ny: float) -> tuple[float, float]:
            return (self.vx + (nx * hw - x0) / cw * self.vw, self.vy + (ny * hh - y0) / ch * self.vh)

        return crop, to_screen


def compose_shot(scene: Scene, view: ShotView, p: float, t: float, dur: float, bg: Image.Image, cursor: Image.Image) -> Image.Image:
    frame = bg.copy()
    cam = view.camera(scene.cam, p)
    crop, to_screen = view.render(cam)
    frame.alpha_composite(view.shadow)
    frame.paste(crop, (view.vx, view.vy), view.mask)
    od = ImageDraw.Draw(frame)
    od.rounded_rectangle([view.vx, view.vy, view.vx + view.vw, view.vy + view.vh], 20, outline=(255, 255, 255, 34), width=2)

    # highlight boxes draw themselves
    for b in scene.boxes:
        if b.start <= p <= b.end:
            k = ease_out((p - b.start) / .12) * (1 - ease_out((p - (b.end - .06)) / .06))
            (x0, y0), (x1, y1) = to_screen(b.x0, b.y0), to_screen(b.x1, b.y1)
            box = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            bd = ImageDraw.Draw(box)
            bd.rounded_rectangle([x0 - 6, y0 - 6, x1 + 6, y1 + 6], 14, outline=(52, 211, 153, int(255 * k)), width=4)
            glow = box.filter(ImageFilter.GaussianBlur(8))
            frame.alpha_composite(glow)
            frame.alpha_composite(box)

    # cursor glides between clicks; ripple on click
    if scene.clicks:
        pts = [(c.at, *to_screen(c.x, c.y)) for c in scene.clicks]
        start = (pts[0][0] - .12, view.vx + view.vw * .55, view.vy + view.vh * .95)
        path = [start] + pts
        cx, cy = path[-1][1], path[-1][2]
        for (ta, xa, ya), (tb, xb, yb) in zip(path, path[1:]):
            if p <= tb:
                k = ease_io((p - ta) / max(1e-6, tb - ta)) if p >= ta else 0
                cx, cy = xa + (xb - xa) * k, ya + (yb - ya) * k
                break
        vis = ease_out((p - start[0]) / .05)
        for c_at, x, y in pts:
            dt = (p - c_at) * dur
            if 0 <= dt < .6:
                rr = 10 + 60 * ease_out(dt / .6)
                rip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(rip).ellipse([x - rr, y - rr, x + rr, y + rr], outline=(255, 255, 255, int(200 * (1 - dt / .6))), width=3)
                frame.alpha_composite(rip)
        if vis > 0:
            press = any(0 <= (p - c.at) * dur < .12 for c in scene.clicks)
            cur = cursor.resize((34, 41)) if press else cursor
            cur = cur.copy()
            cur.putalpha(cur.getchannel("A").point(lambda v: int(v * vis)))
            frame.alpha_composite(cur, (int(cx - 4), int(cy - 2)))

    caption(frame, scene.label, scene.title, t - .35, t - (dur - .35))
    return frame


# ─── Main render ──────────────────────────────────────────────────────────────

def render(voice: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = voice.replace(" ", "_")
    print("narration…", flush=True)
    vos = []
    for s in SCENES:
        a = narrate(s.narration, voice, out_dir / f"vo_{s.key}_{tag}.wav")
        vos.append(a)
        print(f"  {s.key}: {len(a) / SR:.1f}s", flush=True)

    TR = .55  # transition overlap
    durs = [max(4.5, .5 + len(a) / SR + .9) for a in vos]
    durs[0] += 1.2   # intro: room for the push into the window
    durs[-1] += 2.0
    starts = [0.0]
    for d in durs[:-1]:
        starts.append(starts[-1] + d - TR)
    total = starts[-1] + durs[-1]
    print(f"total {total:.1f}s", flush=True)

    n = int(total * SR) + SR
    vo = np.zeros(n, np.float32)
    for a, st in zip(vos, starts):
        i = int((st + .5) * SR)
        vo[i:i + len(a)] += a[: max(0, min(len(a), n - i))]
    sfx = np.zeros(n, np.float32)
    w = whoosh()
    for st in starts[1:]:
        i = int((st - .1) * SR)
        sfx[i:i + len(w)] += w[: max(0, min(len(w), n - i))]
    mus = music(n / SR)
    env = np.convolve((np.abs(vo) > .02).astype(np.float32), np.ones(int(.5 * SR)) / (.5 * SR), mode="same")
    mix = vo * .95 + mus * .2 * (1 - .55 * np.clip(env * 3, 0, 1)) + sfx * .06
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * .92
    wav_path = out_dir / "mix.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((mix * 32767).astype("<i2").tobytes())

    print("visuals…", flush=True)
    bg = background()
    forest, (wx, wy) = forest_scene()
    forest = forest.convert("RGBA")
    logo = Image.open(LOGO).convert("RGBA")
    cursor = make_cursor()
    vig = vignette()
    grains = grain_frames()
    views = {s.key: ShotView(SHOTS / s.shot) for s in SCENES if s.kind == "shot"}

    def scene_frame(i: int, t: float) -> Image.Image:
        s, st, du = SCENES[i], starts[i], durs[i]
        lt = t - st
        p = max(0.0, min(1.0, lt / du))
        if s.kind == "intro":
            # slow push, then dive into the cabin window
            dive = ease_io((lt - (du - 1.3)) / 1.3)
            z = 1 + .04 * min(1, lt / du) + 7 * dive ** 2
            fw, fh = W / z, H / z
            cx = W / 2 + (wx - W / 2) * dive
            cy = H / 2 + (wy - H / 2) * dive
            frame = forest.resize((W, H), Image.BILINEAR, box=(cx - fw / 2, cy - fh / 2, cx + fw / 2, cy + fh / 2))
            a = ease_out(lt / .9) * (1 - ease_out(dive * 2))
            if a > 0:
                layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                layer.alpha_composite(logo.resize((88, 88), Image.LANCZOS), ((W - 88) // 2, 200))
                d = ImageDraw.Draw(layer)
                tw = d.textlength("Notch 3.8", font=F_SEMI(38))
                d.text(((W - tw) / 2, 306), "Notch 3.8", font=F_SEMI(38), fill=(255, 255, 255, 210))
                for j, (txt, col, y) in enumerate([("Study more.", (255, 255, 255), 372), ("Scroll less.", (52, 211, 153), 500)]):
                    k = ease_out((lt - .35 - j * .45) / .6)
                    f = F_BOLD(124)
                    tw = d.textlength(txt, font=f)
                    d.text(((W - tw) / 2, y + int(30 * (1 - k))), txt, font=f, fill=col + (int(255 * k),))
                layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
                frame.alpha_composite(layer)
            if dive > .6:  # warm flash as we pass through the window
                flash = Image.new("RGBA", (W, H), (251, 191, 36, int(255 * min(1, (dive - .6) / .4) * .85)))
                frame.alpha_composite(flash)
            return frame
        if s.kind == "outro":
            frame = forest.copy()
            d = ImageDraw.Draw(frame)
            for j, (txt, f, col, y) in enumerate([
                ("Get Notch 3.8", F_BOLD(100), (255, 255, 255), 250),
                ("notch1.vercel.app", F_SEMI(58), (52, 211, 153), 385),
                ("Free for Windows 10 & 11  ·  Already installed? It updates itself.", F_REG(30), (255, 255, 255), 478),
            ]):
                k = ease_out((lt - .4 - j * .35) / .6)
                tw = d.textlength(txt, font=f)
                d.text(((W - tw) / 2, y + int(26 * (1 - k))), txt, font=f, fill=col + (int((255 if j < 2 else 175) * k),))
            return frame
        return compose_shot(s, views[s.key], p, lt, du, bg, cursor)

    import imageio_ffmpeg

    out_mp4 = out_dir / "Notch-3.8-update.mp4"
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(wav_path),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frames = int(total * FPS)
    for fi in range(frames):
        t = fi / FPS
        active = [i for i in range(len(SCENES)) if starts[i] <= t < starts[i] + durs[i]]
        if len(active) == 1:
            frame = scene_frame(active[0], t)
        else:
            a, b = active[0], active[-1]
            k = ease_io((t - starts[b]) / TR)
            fa, fb = scene_frame(a, t), scene_frame(b, t)
            if SCENES[a].kind == "intro":
                # out of the warm window flash into the first feature
                frame = Image.blend(fa, fb, k)
            elif SCENES[b].kind == "outro":
                frame = Image.blend(fa, fb, k)
            else:
                # whip pan: outgoing slides left, incoming from right, with motion blur
                off = int(W * k)
                frame = Image.new("RGBA", (W, H), BG + (255,))
                frame.alpha_composite(fa, (-off, 0))
                frame.alpha_composite(fb, (W - off, 0))
                blur = int(28 * math.sin(math.pi * k))
                if blur > 1:
                    arr = np.asarray(frame).astype(np.float32)
                    acc = np.zeros_like(arr)
                    taps = 6
                    for j in range(taps):
                        acc += np.roll(arr, int((j - taps / 2) * blur / taps * 2), axis=1)
                    frame = Image.fromarray((acc / taps).astype(np.uint8), "RGBA")
        frame.alpha_composite(vig)
        frame.alpha_composite(grains[fi % len(grains)])
        proc.stdin.write(frame.convert("RGB").tobytes())
        if fi % 150 == 0:
            print(f"  frame {fi}/{frames}", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    (out_dir / "timeline.json").write_text(json.dumps(
        [{"scene": s.key, "start": st, "dur": d} for s, st, d in zip(SCENES, starts, durs)], indent=1))
    print("done:", out_mp4, flush=True)
    return out_mp4


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="Demo Voice")
    ap.add_argument("--out", default=str(ROOT / "scratch" / "media" / "notch-3.8"))
    args = ap.parse_args()
    render(args.voice, Path(args.out))

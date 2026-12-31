"""Procedural scene art.

Every frame is drawn with PIL: layered gradients, blocky characters with
beveled shading, props, fog and light. Nothing is scraped or rehosted, and the
same scene always renders the same way for the same story seed.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import FONTS, HEIGHT, SUPERSAMPLE, WIDTH

SW = int(WIDTH * SUPERSAMPLE)
SH = int(HEIGHT * SUPERSAMPLE)

MOODS = {
    "horror":    {"sky": ("#05070F", "#131A2B", "#2A1220"), "light": "#FF3B30", "ambient": "#7FA8C9", "haze": "#1B2A3A"},
    "mystery":   {"sky": ("#060B16", "#122238", "#3A2440"), "light": "#FFB35C", "ambient": "#8FB8D8", "haze": "#22344A"},
    "heartfelt": {"sky": ("#1B1430", "#5A2E4A", "#F08A5D"), "light": "#FFC98A", "ambient": "#FFD9B0", "haze": "#6B4155"},
    "comedy":    {"sky": ("#101A3A", "#2C4A8A", "#FFB03A"), "light": "#FFD23F", "ambient": "#BFE3FF", "haze": "#3B5A8A"},
    "epic":      {"sky": ("#080B1E", "#1B2350", "#8A2B1E"), "light": "#FF8A1E", "ambient": "#9FB6FF", "haze": "#2A2F55"},
}

FONT_BLACK = FONTS / "Poppins-Black.ttf"
FONT_BOLD = FONTS / "Poppins-Bold.ttf"


def _rgb(hexcolor: str) -> tuple[int, int, int]:
    hexcolor = hexcolor.lstrip("#")
    return tuple(int(hexcolor[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(str(path), size)
    except Exception:
        return ImageFont.load_default()


def gradient(size, stops, vertical=True) -> Image.Image:
    """Multi-stop gradient built with numpy for speed."""
    w, h = size
    keys = np.array([_rgb(c) for c in stops], dtype=np.float32)
    positions = np.linspace(0, 1, len(keys))
    n = h if vertical else w
    xs = np.linspace(0, 1, n)
    ramp = np.stack([np.interp(xs, positions, keys[:, c]) for c in range(3)], axis=1)
    ramp = ramp.astype(np.uint8)
    if vertical:
        arr = np.repeat(ramp[:, None, :], w, axis=1)
    else:
        arr = np.repeat(ramp[None, :, :], h, axis=0)
    return Image.fromarray(arr, "RGB")


def glow_layer(size, draw_fn, blur=40) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    return layer.filter(ImageFilter.GaussianBlur(blur))


def _stars(draw, rng, count, w, h, max_y=0.75, color=(255, 255, 255)):
    for _ in range(count):
        x = rng.uniform(0, w)
        y = rng.uniform(0, h * max_y)
        r = rng.choice([1, 1, 1, 2, 2, 3]) * SUPERSAMPLE
        a = rng.randint(40, 210)
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(*color, a))


def _moon(img, cx, cy, r, tint=(246, 243, 238), glow=(150, 190, 255)):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([cx - r * 2.6, cy - r * 2.6, cx + r * 2.6, cy + r * 2.6], fill=(*glow, 26))
    layer = layer.filter(ImageFilter.GaussianBlur(int(r * 0.55)))
    img.alpha_composite(layer)
    layer2 = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d2 = ImageDraw.Draw(layer2)
    d2.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*tint, 255))
    for (ox, oy, rr, a) in [(-0.32, -0.18, 0.22, 26), (0.28, 0.22, 0.3, 22), (-0.05, 0.44, 0.16, 18)]:
        d2.ellipse([cx + r * ox - r * rr, cy + r * oy - r * rr,
                    cx + r * ox + r * rr, cy + r * oy + r * rr], fill=(200, 196, 188, a))
    img.alpha_composite(layer2)


def _fog(img, color, bands=3, rng=None, alpha=26, y_range=(0.45, 0.95)):
    rng = rng or random.Random(7)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(bands):
        y = rng.uniform(*y_range) * SH
        h = rng.uniform(60, 220) * SUPERSAMPLE
        d.ellipse([-SW * 0.3, y, SW * 1.3, y + h], fill=(*_rgb(color), alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(60 * SUPERSAMPLE))
    img.alpha_composite(layer) if img.mode == "RGBA" else img.paste(layer, (0, 0), layer)


def _building(d, x, y, w, h, body, lit, rng, windows=True):
    d.rectangle([x, y, x + w, y + h], fill=body)
    if windows:
        cols = max(1, int(w // (26 * SUPERSAMPLE)))
        rows = max(1, int(h // (34 * SUPERSAMPLE)))
        for c in range(cols):
            for r in range(rows):
                if rng.random() < 0.42:
                    wx = x + 10 * SUPERSAMPLE + c * (w - 20 * SUPERSAMPLE) / cols
                    wy = y + 12 * SUPERSAMPLE + r * (h - 20 * SUPERSAMPLE) / rows
                    ww = (w - 20 * SUPERSAMPLE) / cols * 0.55
                    wh = (h - 20 * SUPERSAMPLE) / rows * 0.5
                    d.rectangle([wx, wy, wx + ww, wy + wh], fill=lit)


def _tree(d, x, base, h, color, rng, leaves=True):
    w = h * 0.13
    d.polygon([(x - w, base), (x + w, base), (x + w * 0.6, base - h), (x - w * 0.6, base - h)], fill=color)
    if leaves:
        for i in range(5):
            cy = base - h * (0.62 + i * 0.09)
            rw = h * (0.32 - i * 0.04)
            rh = h * 0.16
            d.ellipse([x - rw, cy - rh, x + rw, cy + rh], fill=color)


def _lamp(img, x, base, h, color=(255, 214, 150)):
    d = ImageDraw.Draw(img)
    top = base - h
    d.rectangle([x - 5 * SUPERSAMPLE, top, x + 5 * SUPERSAMPLE, base], fill=(16, 16, 22))
    d.rectangle([x - 30 * SUPERSAMPLE, top - 12 * SUPERSAMPLE, x + 30 * SUPERSAMPLE, top], fill=(20, 20, 26))
    d.ellipse([x - 12 * SUPERSAMPLE, top, x + 12 * SUPERSAMPLE, top + 18 * SUPERSAMPLE], fill=color)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.polygon([(x - 18 * SUPERSAMPLE, top), (x + 18 * SUPERSAMPLE, top),
                (x + 210 * SUPERSAMPLE, base + 20 * SUPERSAMPLE), (x - 210 * SUPERSAMPLE, base + 20 * SUPERSAMPLE)],
               fill=(*color, 24))
    ld.ellipse([x - 120 * SUPERSAMPLE, base - 40 * SUPERSAMPLE, x + 120 * SUPERSAMPLE, base + 40 * SUPERSAMPLE],
               fill=(*color, 34))
    layer = layer.filter(ImageFilter.GaussianBlur(26 * SUPERSAMPLE))
    img.alpha_composite(layer) if img.mode == "RGBA" else img.paste(layer, (0, 0), layer)


# --------------------------------------------------------------------------
# Backgrounds
# --------------------------------------------------------------------------

def bg_street(rng, mood, time="night"):
    m = MOODS[mood]
    sky = gradient((SW, SH), m["sky"])
    img = sky.convert("RGBA")
    d = ImageDraw.Draw(img)
    if time in ("night", "dusk"):
        _stars(d, rng, 190, SW, SH, 0.62)
        _moon(img, SW * rng.uniform(0.62, 0.82), SH * rng.uniform(0.12, 0.2), 64 * SUPERSAMPLE,
              glow=_rgb(m["ambient"]))
    horizon = SH * 0.66
    # distant hills
    d.polygon([(0, horizon), (SW * 0.22, horizon - 90 * SUPERSAMPLE), (SW * 0.5, horizon - 20 * SUPERSAMPLE),
               (SW * 0.78, horizon - 120 * SUPERSAMPLE), (SW, horizon - 40 * SUPERSAMPLE),
               (SW, horizon + 40 * SUPERSAMPLE), (0, horizon + 40 * SUPERSAMPLE)],
              fill=(10, 12, 22))
    # houses
    for i, (bx, bw, bh) in enumerate([(0.02, 0.24, 0.14), (0.28, 0.2, 0.11), (0.72, 0.26, 0.15)]):
        x = bx * SW
        w = bw * SW
        h = bh * SH
        y = horizon - h
        _building(d, x, y, w, h, (18, 20, 32), (255, 196, 120), rng)
        d.polygon([(x - 10 * SUPERSAMPLE, y), (x + w / 2, y - h * 0.4), (x + w + 10 * SUPERSAMPLE, y)],
                  fill=(14, 15, 24))
    # road
    road_top = horizon + 40 * SUPERSAMPLE
    d.polygon([(SW * 0.32, road_top), (SW * 0.68, road_top), (SW * 1.25, SH), (-SW * 0.25, SH)],
              fill=(20, 20, 26))
    d.polygon([(SW * 0.46, road_top), (SW * 0.54, road_top), (SW * 0.72, SH), (SW * 0.28, SH)],
              fill=(28, 28, 36))
    for i in range(7):
        t = i / 7
        y1 = road_top + (SH - road_top) * (t ** 1.6)
        y2 = road_top + (SH - road_top) * ((t + 0.06) ** 1.6)
        w1 = 6 * SUPERSAMPLE * (1 + t * 4)
        d.rectangle([SW * 0.5 - w1, y1, SW * 0.5 + w1, y2], fill=(196, 186, 150))
    _lamp(img, SW * 0.2, SH * 0.86, SH * 0.34, _rgb(m["light"]))
    _tree(d, SW * 0.9, SH * 0.8, SH * 0.34, (8, 10, 16), rng)
    _fog(img, m["haze"], 3, rng, 22, (0.55, 0.9))
    return img, SH * 0.88


def bg_bedroom(rng, mood, time="night"):
    m = MOODS[mood]
    wall = gradient((SW, SH), ("#1A1626", "#241B2E", "#141019"))
    img = wall.convert("RGBA")
    d = ImageDraw.Draw(img)
    # window with night outside
    wx, wy, ww, wh = SW * 0.52, SH * 0.14, SW * 0.34, SH * 0.3
    d.rectangle([wx - 10, wy - 10, wx + ww + 10, wy + wh + 10], fill=(12, 12, 18))
    outside = gradient((int(ww), int(wh)), m["sky"]).convert("RGBA")
    od = ImageDraw.Draw(outside)
    _stars(od, rng, 60, ww, wh, 0.8)
    _moon(outside, ww * 0.7, wh * 0.3, 26 * SUPERSAMPLE, glow=_rgb(m["ambient"]))
    img.paste(outside, (int(wx), int(wy)))
    d = ImageDraw.Draw(img)
    d.rectangle([wx, wy + wh * 0.48, wx + ww, wy + wh * 0.48 + 8], fill=(20, 18, 26))
    d.rectangle([wx + ww * 0.48, wy, wx + ww * 0.48 + 8, wy + wh], fill=(20, 18, 26))
    # bed
    by = SH * 0.7
    d.rectangle([SW * 0.04, by, SW * 0.5, by + SH * 0.22], fill=(40, 32, 52))
    d.rectangle([SW * 0.04, by - SH * 0.06, SW * 0.5, by + SH * 0.02], fill=(72, 54, 86))
    d.rectangle([SW * 0.06, by - SH * 0.1, SW * 0.2, by], fill=(226, 218, 230))
    # desk + lamp
    d.rectangle([SW * 0.66, SH * 0.66, SW * 0.97, SH * 0.7], fill=(52, 40, 42))
    d.rectangle([SW * 0.7, SH * 0.7, SW * 0.72, SH * 0.86], fill=(36, 28, 30))
    d.rectangle([SW * 0.93, SH * 0.7, SW * 0.95, SH * 0.86], fill=(36, 28, 30))
    d.rectangle([SW * 0.86, SH * 0.58, SW * 0.9, SH * 0.66], fill=(40, 40, 48))
    d.polygon([(SW * 0.83, SH * 0.58), (SW * 0.93, SH * 0.58), (SW * 0.9, SH * 0.52), (SW * 0.86, SH * 0.52)],
              fill=(255, 214, 150))
    # rug
    d.ellipse([SW * 0.2, SH * 0.88, SW * 0.8, SH * 0.99], fill=(38, 30, 44))
    # poster
    d.rectangle([SW * 0.08, SH * 0.16, SW * 0.26, SH * 0.34], fill=(60, 40, 60))
    d.rectangle([SW * 0.1, SH * 0.18, SW * 0.24, SH * 0.32], fill=_rgb(m["light"]) + (255,))
    _fog(img, m["haze"], 2, rng, 18, (0.6, 0.95))
    return img, SH * 0.9


def bg_basement(rng, mood, time="night"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#12141C", "#20222C", "#0D0F15")).convert("RGBA")
    d = ImageDraw.Draw(img)
    # wall blocks
    for row in range(14):
        y = SH * 0.08 + row * SH * 0.06
        off = (row % 2) * 40 * SUPERSAMPLE
        for col in range(-1, 14):
            x = col * 100 * SUPERSAMPLE + off
            d.rectangle([x, y, x + 96 * SUPERSAMPLE, y + SH * 0.055], outline=(32, 34, 44), width=2)
    # stairs
    for i in range(9):
        d.rectangle([SW * 0.62 + i * 26 * SUPERSAMPLE, SH * 0.12 + i * 30 * SUPERSAMPLE,
                     SW * 1.02, SH * 0.12 + (i + 1) * 30 * SUPERSAMPLE], fill=(28, 24, 24))
    # door
    d.rectangle([SW * 0.08, SH * 0.38, SW * 0.3, SH * 0.82], fill=(20, 16, 16))
    d.rectangle([SW * 0.09, SH * 0.39, SW * 0.29, SH * 0.81], outline=(40, 32, 30), width=6)
    d.ellipse([SW * 0.26, SH * 0.59, SW * 0.275, SH * 0.61], fill=(150, 130, 90))
    # bulb
    bx, by = SW * 0.55, SH * 0.2
    d.line([bx, 0, bx, by], fill=(60, 60, 60), width=4)
    d.ellipse([bx - 12 * SUPERSAMPLE, by, bx + 12 * SUPERSAMPLE, by + 26 * SUPERSAMPLE], fill=(255, 226, 170))
    layer = glow_layer(img.size, lambda g: g.ellipse(
        [bx - 260 * SUPERSAMPLE, by - 60 * SUPERSAMPLE, bx + 260 * SUPERSAMPLE, by + 640 * SUPERSAMPLE],
        fill=(255, 200, 130, 40)), 70)
    img.alpha_composite(layer)
    # boxes
    for (bx_, by_, bw, bh) in [(0.36, 0.78, 0.14, 0.1), (0.5, 0.8, 0.1, 0.08)]:
        d.rectangle([SW * bx_, SH * by_, SW * (bx_ + bw), SH * (by_ + bh)], fill=(48, 36, 26))
        d.rectangle([SW * bx_, SH * by_, SW * (bx_ + bw), SH * (by_ + 0.012)], fill=(62, 46, 32))
    _fog(img, m["haze"], 3, rng, 30, (0.55, 0.95))
    return img, SH * 0.9


def bg_bus(rng, mood, time="dusk"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#16121C", "#251D26", "#0C0A0E")).convert("RGBA")
    d = ImageDraw.Draw(img)
    vx, vy = SW * 0.5, SH * 0.42
    far = SW * 0.24
    # ceiling and floor wedges
    d.polygon([(0, 0), (SW, 0), (vx + far, vy - SH * 0.10), (vx - far, vy - SH * 0.10)], fill=(38, 32, 40))
    d.polygon([(0, SH), (SW, SH), (vx + far, vy + SH * 0.04), (vx - far, vy + SH * 0.04)], fill=(30, 25, 32))
    # side walls
    d.polygon([(0, 0), (vx - far, vy - SH * 0.10), (vx - far, vy + SH * 0.04), (0, SH)], fill=(30, 24, 30))
    d.polygon([(SW, 0), (vx + far, vy - SH * 0.10), (vx + far, vy + SH * 0.04), (SW, SH)], fill=(30, 24, 30))
    # window bands with passing night light
    for side in (0, 1):
        for i in range(4):
            t0 = (i / 4) ** 1.1
            t1 = ((i + 0.86) / 4) ** 1.1
            def wx(t):
                return (0 + far * t) if side == 0 else (SW - far * t)
            def wy_top(t):
                return SH * 0.16 + (vy - SH * 0.10 - SH * 0.16) * t
            def wy_bot(t):
                return SH * 0.40 + (vy + SH * 0.02 - SH * 0.40) * t
            x0, x1 = wx(t0), wx(t1)
            pts = [(x0, wy_top(t0)), (x1, wy_top(t1)), (x1, wy_bot(t1)), (x0, wy_bot(t0))]
            sky = _mix(_rgb(m["sky"][1]), (10, 12, 26), 0.35)
            d.polygon(pts, fill=sky)
            d.line([pts[0], pts[1]], fill=(18, 16, 22), width=int(6 * SUPERSAMPLE))
            d.line([pts[3], pts[2]], fill=(18, 16, 22), width=int(6 * SUPERSAMPLE))
            # passing streetlights
            d.line([pts[0], pts[3]], fill=(18, 16, 22), width=int(5 * SUPERSAMPLE))
            d.line([pts[1], pts[2]], fill=(18, 16, 22), width=int(5 * SUPERSAMPLE))
            if i % 2 == 0:
                cxw = (x0 + x1) / 2
                cyw = (pts[0][1] + pts[3][1]) / 2
                d.ellipse([cxw - 18 * SUPERSAMPLE, cyw - 30 * SUPERSAMPLE,
                           cxw + 18 * SUPERSAMPLE, cyw + 30 * SUPERSAMPLE], fill=(255, 214, 150, 90))
    # seat rows, near to far
    for i in range(5):
        t = 1 - (i / 5) ** 1.25
        y = vy + (SH - vy) * t
        h = SH * 0.06 + (SH * 0.24) * t
        w = SW * 0.07 + SW * 0.16 * t
        for side in (0, 1):
            x = SW * 0.5 - w - (SW * 0.10) * t if side == 0 else SW * 0.5 + (SW * 0.10) * t
            seat = (46, 34, 52) if i % 2 else (54, 40, 60)
            d.rounded_rectangle([x, y - h, x + w, y], radius=int(10 * SUPERSAMPLE), fill=seat)
            d.rounded_rectangle([x, y - h, x + w, y - h * 0.62], radius=int(10 * SUPERSAMPLE),
                                fill=_mix(seat, (255, 255, 255), 0.12))
            d.rectangle([x + w * 0.12, y, x + w * 0.2, y + h * 0.5], fill=(24, 20, 26))
            d.rectangle([x + w * 0.8, y, x + w * 0.88, y + h * 0.5], fill=(24, 20, 26))
    # aisle floor
    d.polygon([(vx - far * 0.7, vy + SH * 0.04), (vx + far * 0.7, vy + SH * 0.04),
               (SW * 0.78, SH), (SW * 0.22, SH)], fill=(26, 22, 28))
    # front dash, mirror, driver
    d.rectangle([vx - SW * 0.17, vy - SH * 0.055, vx + SW * 0.17, vy - SH * 0.005], fill=(22, 18, 24))
    d.rounded_rectangle([vx - SW * 0.035, vy - SH * 0.07, vx + SW * 0.035, vy - SH * 0.055],
                        radius=6, fill=(40, 36, 42))
    d.ellipse([vx - SW * 0.16, vy - SH * 0.10, vx - SW * 0.11, vy - SH * 0.06], fill=(30, 28, 34))
    # ceiling lights
    for i in range(4):
        t = i / 4
        x = vx - SW * 0.22 * (1 - t) + SW * 0.44 * (1 - t) * 0
        y = SH * 0.06 + (vy - SH * 0.10 - SH * 0.06) * t
        for side in (-1, 1):
            cx2 = vx + side * SW * (0.20 - 0.10 * t)
            d.rounded_rectangle([cx2 - SW * 0.05, y, cx2 + SW * 0.05, y + 9 * SUPERSAMPLE],
                                radius=4, fill=(255, 240, 202))
            gl = glow_layer(img.size, lambda g, cx2=cx2, y=y: g.ellipse(
                [cx2 - SW * 0.16, y - 30, cx2 + SW * 0.16, y + 150], fill=(255, 232, 180, 26)), 30)
            img.alpha_composite(gl)
    d = ImageDraw.Draw(img)
    _fog(img, m["haze"], 2, rng, 14, (0.35, 0.8))
    return img, SH * 0.9


def bg_school_hall(rng, mood, time="day"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#23252E", "#2E303B", "#171820")).convert("RGBA")
    d = ImageDraw.Draw(img)
    vx, vy = SW * 0.5, SH * 0.5
    far_x = SW * 0.30
    far_top = SH * 0.33

    def L(a, b, t):
        return a + (b - a) * t

    # floor and ceiling
    d.polygon([(0, SH), (SW, SH), (vx + far_x, vy), (vx - far_x, vy)], fill=(52, 50, 60))
    d.polygon([(0, 0), (SW, 0), (vx + far_x, far_top), (vx - far_x, far_top)], fill=(28, 28, 36))
    # floor perspective lines
    for i in range(7):
        t = (i / 7) ** 1.6
        y = vy + (SH - vy) * t
        d.line([(0, y), (SW, y)], fill=(60, 58, 70), width=max(1, int(5 * (1 - t))))
    # walls
    d.polygon([(0, 0), (vx - far_x, far_top), (vx - far_x, vy), (0, SH)], fill=(38, 40, 52))
    d.polygon([(SW, 0), (vx + far_x, far_top), (vx + far_x, vy), (SW, SH)], fill=(38, 40, 52))

    # locker banks receding down both walls
    for side in (0, 1):
        for i in range(6):
            t0 = (i / 6) ** 1.15
            t1 = ((i + 1) / 6) ** 1.15
            def wall_x(t):
                return L(0, far_x, t) if side == 0 else SW - L(0, far_x, t)
            def top_y(t):
                return L(0, far_top, t)
            def bot_y(t):
                return L(SH, vy, t)
            pts = [(wall_x(t0), top_y(t0) + (bot_y(t0) - top_y(t0)) * 0.18),
                   (wall_x(t1), top_y(t1) + (bot_y(t1) - top_y(t1)) * 0.18),
                   (wall_x(t1), bot_y(t1) - (bot_y(t1) - top_y(t1)) * 0.1),
                   (wall_x(t0), bot_y(t0) - (bot_y(t0) - top_y(t0)) * 0.1)]
            col = (46, 62, 78) if i % 2 else (40, 54, 70)
            d.polygon(pts, fill=col, outline=(26, 34, 44))
            # handles
            mx = L(wall_x(t0), wall_x(t1), 0.72)
            my = L(pts[0][1], pts[2][1], 0.5)
            d.rectangle([mx - 2 * SUPERSAMPLE, my, mx + 2 * SUPERSAMPLE, my + 14 * SUPERSAMPLE],
                        fill=(190, 196, 200))
    # end wall + double doors
    d.rectangle([vx - far_x, far_top, vx + far_x, vy], fill=(34, 36, 46))
    d.rectangle([vx - SW * 0.07, far_top + SH * 0.06, vx + SW * 0.07, vy], fill=(22, 24, 32))
    d.rectangle([vx - SW * 0.062, far_top + SH * 0.075, vx - SW * 0.006, vy - SH * 0.01], fill=(74, 92, 112))
    d.rectangle([vx + SW * 0.006, far_top + SH * 0.075, vx + SW * 0.062, vy - SH * 0.01], fill=(74, 92, 112))
    d.rectangle([vx - SW * 0.006, far_top + SH * 0.075, vx + SW * 0.006, vy - SH * 0.01], fill=(24, 26, 34))
    # exit sign
    d.rounded_rectangle([vx - SW * 0.035, far_top + SH * 0.015, vx + SW * 0.035, far_top + SH * 0.045],
                        radius=4, fill=(180, 32, 32))
    d.text((vx - SW * 0.018, far_top + SH * 0.021), "EXIT", font=_font(FONT_BOLD, int(20 * SUPERSAMPLE)),
           fill=(255, 240, 240))
    # ceiling lights
    for i in range(3):
        t = i / 3
        y = L(0, far_top, t) + 10 * SUPERSAMPLE
        w = L(SW * 0.09, SW * 0.03, t)
        d.rectangle([vx - w, y, vx + w, y + 8 * SUPERSAMPLE], fill=(255, 246, 216))
        glow = glow_layer(img.size, lambda g, y=y, w=w: g.ellipse(
            [vx - w * 3, y - 20 * SUPERSAMPLE, vx + w * 3, y + 90 * SUPERSAMPLE],
            fill=(255, 236, 190, 30)), 30)
        img.alpha_composite(glow)
    d = ImageDraw.Draw(img)
    _fog(img, m["haze"], 2, rng, 12, (0.35, 0.85))
    return img, SH * 0.9


def bg_classroom(rng, mood, time="day"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#20222A", "#2C2E38", "#16171D")).convert("RGBA")
    d = ImageDraw.Draw(img)
    # chalkboard
    d.rectangle([SW * 0.16, SH * 0.14, SW * 0.84, SH * 0.44], fill=(24, 44, 36))
    d.rectangle([SW * 0.16, SH * 0.14, SW * 0.84, SH * 0.44], outline=(74, 58, 42), width=10)
    chalk = ImageDraw.Draw(img)
    for i in range(3):
        y = SH * (0.2 + i * 0.06)
        chalk.line([SW * 0.22, y, SW * (0.5 + 0.2 * rng.random()), y], fill=(210, 220, 210, 90), width=4)
    # windows right
    d.rectangle([SW * 0.86, SH * 0.12, SW * 0.99, SH * 0.5], fill=_rgb(m["sky"][1]))
    # desks
    for row in range(4):
        t = row / 4
        y = SH * (0.62 + t * 0.2)
        for col in range(3):
            x = SW * (0.12 + col * 0.28) + (t * SW * 0.02)
            w = SW * 0.2
            h = SH * (0.05 + t * 0.02)
            d.rectangle([x, y, x + w, y + h], fill=(58, 44, 36))
            d.rectangle([x + w * 0.1, y + h, x + w * 0.15, y + h + SH * 0.06], fill=(40, 32, 28))
    _fog(img, m["haze"], 2, rng, 12, (0.5, 0.9))
    return img, SH * 0.9


def bg_forest(rng, mood, time="dusk"):
    m = MOODS[mood]
    img = gradient((SW, SH), m["sky"]).convert("RGBA")
    d = ImageDraw.Draw(img)
    _moon(img, SW * 0.72, SH * 0.16, 44 * SUPERSAMPLE, glow=_rgb(m["ambient"]))
    for depth, (col, count, hscale) in enumerate([((18, 26, 30), 12, 0.5), ((10, 16, 20), 8, 0.75), ((5, 8, 11), 5, 1.0)]):
        for _ in range(count):
            x = rng.uniform(-0.05, 1.05) * SW
            _tree(d, x, SH * (0.78 + depth * 0.05), SH * hscale * rng.uniform(0.5, 0.9), col, rng,
                  leaves=depth < 2)
    # path
    d.polygon([(SW * 0.42, SH * 0.8), (SW * 0.58, SH * 0.8), (SW * 0.85, SH), (SW * 0.15, SH)],
              fill=(30, 26, 24))
    # fireflies
    for _ in range(26):
        x, y = rng.uniform(0, SW), rng.uniform(SH * 0.4, SH * 0.95)
        r = rng.uniform(2, 5) * SUPERSAMPLE
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 224, 120, 180))
    _fog(img, m["haze"], 4, rng, 30, (0.5, 0.95))
    return img, SH * 0.92


def bg_hospital(rng, mood, time="night"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#0C1418", "#16242A", "#080E12")).convert("RGBA")
    d = ImageDraw.Draw(img)
    cx, cy = SW * 0.5, SH * 0.44
    d.polygon([(0, SH), (SW, SH), (SW * 0.66, cy), (SW * 0.34, cy)], fill=(30, 44, 48))
    for i in range(4):
        t = (i / 4) ** 1.4
        y = cy + (SH - cy) * t
        d.line([(0, y), (SW, y)], fill=(40, 56, 60), width=3)
    for side in (0, 1):
        pts = [(0, 0), (SW * 0.36, cy - SH * 0.24), (SW * 0.34, cy), (0, SH)] if side == 0 else \
              [(SW, 0), (SW * 0.64, cy - SH * 0.24), (SW * 0.66, cy), (SW, SH)]
        d.polygon(pts, fill=(28, 40, 46))
    # doors
    for i in range(3):
        x = SW * (0.08 + i * 0.08)
        d.rectangle([x, SH * 0.36, x + SW * 0.06, SH * 0.6], fill=(22, 34, 40))
    # gurney
    d.rectangle([SW * 0.62, SH * 0.68, SW * 0.92, SH * 0.74], fill=(190, 198, 202))
    d.rectangle([SW * 0.64, SH * 0.74, SW * 0.9, SH * 0.78], fill=(120, 130, 138))
    # fluorescent tubes
    for i in range(3):
        y = SH * (0.1 + i * 0.09)
        d.rectangle([SW * 0.44, y, SW * 0.56, y + 8], fill=(220, 245, 255))
    _fog(img, "#2C4A55", 3, rng, 24, (0.4, 0.9))
    return img, SH * 0.92


def bg_diner(rng, mood, time="night"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#1A1016", "#2A1620", "#120A0E")).convert("RGBA")
    d = ImageDraw.Draw(img)
    # window with neon street
    d.rectangle([SW * 0.06, SH * 0.12, SW * 0.44, SH * 0.42], fill=(14, 12, 22))
    _stars(d, rng, 30, SW * 0.4, SH * 0.3, 1.0)
    # neon sign
    d.rounded_rectangle([SW * 0.5, SH * 0.1, SW * 0.92, SH * 0.2], radius=24, fill=(40, 12, 24))
    d.rounded_rectangle([SW * 0.5, SH * 0.1, SW * 0.92, SH * 0.2], radius=24, outline=_rgb(m["light"]), width=8)
    # counter
    d.rectangle([0, SH * 0.58, SW, SH * 0.66], fill=(64, 34, 40))
    d.rectangle([0, SH * 0.66, SW, SH * 0.7], fill=(46, 24, 30))
    for i in range(5):
        x = SW * (0.08 + i * 0.19)
        d.ellipse([x - 34 * SUPERSAMPLE, SH * 0.52, x + 34 * SUPERSAMPLE, SH * 0.6], fill=(80, 30, 40))
        d.rectangle([x - 6 * SUPERSAMPLE, SH * 0.6, x + 6 * SUPERSAMPLE, SH * 0.78], fill=(60, 60, 66))
    # stools
    for i in range(4):
        x = SW * (0.14 + i * 0.24)
        d.ellipse([x - 40 * SUPERSAMPLE, SH * 0.84, x + 40 * SUPERSAMPLE, SH * 0.9], fill=(90, 40, 48))
        d.rectangle([x - 8 * SUPERSAMPLE, SH * 0.9, x + 8 * SUPERSAMPLE, SH * 0.97], fill=(60, 60, 66))
    _fog(img, m["haze"], 2, rng, 20, (0.5, 0.9))
    return img, SH * 0.95


def bg_space(rng, mood, time="night"):
    img = gradient((SW, SH), ("#02030A", "#060A1C", "#0B0618")).convert("RGBA")
    d = ImageDraw.Draw(img)
    _stars(d, rng, 420, SW, SH, 1.0)
    # planet
    px, py, pr = SW * 0.72, SH * 0.24, SW * 0.2
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(36, 52, 92))
    d.ellipse([px - pr, py - pr, px + pr * 0.55, py + pr * 0.4], fill=(52, 74, 120))
    layer = glow_layer(img.size, lambda g: g.ellipse([px - pr * 1.4, py - pr * 1.4, px + pr * 1.4, py + pr * 1.4],
                                                     fill=(80, 130, 255, 30)), 60)
    img.alpha_composite(layer)
    # station window frame
    d.rectangle([SW * 0.02, SH * 0.06, SW * 0.98, SH * 0.72], outline=(40, 48, 66), width=26)
    # console
    d.rectangle([SW * 0.1, SH * 0.74, SW * 0.9, SH * 0.86], fill=(24, 28, 40))
    for i in range(4):
        d.rectangle([SW * (0.14 + i * 0.19), SH * 0.76, SW * (0.14 + i * 0.19) + SW * 0.14, SH * 0.8],
                    fill=(20, 60, 70))
        d.rectangle([SW * (0.14 + i * 0.19), SH * 0.76, SW * (0.14 + i * 0.19) + SW * 0.14, SH * 0.8],
                    outline=(60, 200, 220), width=3)
    return img, SH * 0.93


def bg_beach(rng, mood, time="dusk"):
    m = MOODS[mood]
    img = gradient((SW, SH), (m["sky"][0], m["sky"][2], "#2A2340")).convert("RGBA")
    d = ImageDraw.Draw(img)
    horizon = SH * 0.56
    _moon(img, SW * 0.7, SH * 0.22, 50 * SUPERSAMPLE, glow=_rgb(m["ambient"]))
    # ocean
    d.rectangle([0, horizon, SW, SH], fill=(18, 30, 52))
    for i in range(26):
        y = horizon + (SH - horizon) * (i / 26) ** 1.5
        amp = 4 + i * 1.2
        pts = [(x, y + math.sin(x / 90 + i) * amp) for x in range(0, SW + 40, 40)]
        d.line(pts, fill=(40 + i, 70 + i, 110 + i), width=3)
    # moon reflection
    for i in range(12):
        y = horizon + i * 14 * SUPERSAMPLE
        w = (60 - i * 3) * SUPERSAMPLE
        d.rectangle([SW * 0.7 - w, y, SW * 0.7 + w, y + 5], fill=(255, 220, 170, 70))
    # sand
    d.polygon([(0, SH * 0.82), (SW, SH * 0.78), (SW, SH), (0, SH)], fill=(60, 48, 40))
    _fog(img, m["haze"], 3, rng, 18, (0.55, 0.85))
    return img, SH * 0.92


def bg_cabin(rng, mood, time="night"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#1A120E", "#2A1A12", "#100A08")).convert("RGBA")
    d = ImageDraw.Draw(img)
    for i in range(18):
        y = SH * 0.06 + i * SH * 0.055
        d.rectangle([0, y, SW, y + SH * 0.05], fill=(44 + (i % 3) * 4, 30, 22))
    # window
    d.rectangle([SW * 0.62, SH * 0.14, SW * 0.9, SH * 0.4], fill=(10, 16, 30))
    _stars(d, rng, 40, SW * 0.28, SH * 0.26, 1.0)
    d.rectangle([SW * 0.62, SH * 0.14, SW * 0.9, SH * 0.4], outline=(30, 20, 14), width=12)
    d.rectangle([SW * 0.75, SH * 0.14, SW * 0.77, SH * 0.4], fill=(30, 20, 14))
    # fireplace
    d.rectangle([SW * 0.08, SH * 0.5, SW * 0.36, SH * 0.72], fill=(30, 22, 18))
    d.rectangle([SW * 0.1, SH * 0.54, SW * 0.34, SH * 0.72], fill=(18, 10, 8))
    d.ellipse([SW * 0.13, SH * 0.64, SW * 0.31, SH * 0.73], fill=(255, 140, 50))
    layer = glow_layer(img.size, lambda g: g.ellipse([SW * 0.05, SH * 0.5, SW * 0.4, SH * 0.85],
                                                     fill=(255, 120, 40, 40)), 80)
    img.alpha_composite(layer)
    # table
    d.rectangle([SW * 0.5, SH * 0.78, SW * 0.92, SH * 0.83], fill=(50, 34, 24))
    _fog(img, m["haze"], 2, rng, 18, (0.6, 0.95))
    return img, SH * 0.93


def bg_attic(rng, mood, time="night"):
    m = MOODS[mood]
    img = gradient((SW, SH), ("#100C10", "#1E1418", "#080608")).convert("RGBA")
    d = ImageDraw.Draw(img)
    # roof beams
    d.polygon([(0, SH * 0.32), (SW * 0.5, 0), (SW, SH * 0.32)], fill=(26, 18, 16))
    d.line([(0, SH * 0.32), (SW * 0.5, 0)], fill=(46, 32, 26), width=20)
    d.line([(SW, SH * 0.32), (SW * 0.5, 0)], fill=(46, 32, 26), width=20)
    for i in range(4):
        x = SW * (0.14 + i * 0.24)
        d.line([(x, SH * 0.32), (x, SH * 0.9)], fill=(40, 28, 22), width=16)
    # round window
    d.ellipse([SW * 0.42, SH * 0.12, SW * 0.58, SH * 0.26], fill=(14, 18, 34))
    _moon(img, SW * 0.5, SH * 0.19, 26 * SUPERSAMPLE, glow=_rgb(m["ambient"]))
    # boxes
    for (bx, by, bw, bh) in [(0.06, 0.72, 0.24, 0.16), (0.66, 0.76, 0.26, 0.14), (0.34, 0.82, 0.2, 0.1)]:
        d.rectangle([SW * bx, SH * by, SW * (bx + bw), SH * (by + bh)], fill=(44, 32, 24))
        d.rectangle([SW * bx, SH * by, SW * (bx + bw), SH * (by + 0.012)], fill=(58, 42, 30))
    _fog(img, m["haze"], 3, rng, 26, (0.5, 0.95))
    return img, SH * 0.9


def bg_void(rng, mood, time="night"):
    img = Image.new("RGBA", (SW, SH), (6, 6, 10, 255))
    d = ImageDraw.Draw(img)
    _stars(d, rng, 160, SW, SH, 1.0)
    # floating memory orbs
    for i in range(9):
        x, y = rng.uniform(0.1, 0.9) * SW, rng.uniform(0.12, 0.75) * SH
        r = rng.uniform(20, 52) * SUPERSAMPLE
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 210, 140, 40))
        d.ellipse([x - r * 0.4, y - r * 0.4, x + r * 0.4, y + r * 0.4], fill=(255, 236, 200, 120))
    # reflective floor
    d.rectangle([0, SH * 0.82, SW, SH], fill=(10, 10, 16))
    d.rectangle([0, SH * 0.82, SW, SH * 0.83], fill=(60, 50, 70))
    _fog(img, "#2A2438", 4, rng, 26, (0.5, 0.95))
    return img, SH * 0.9


BG_BUILDERS = {
    "street": bg_street, "bedroom": bg_bedroom, "basement": bg_basement, "bus": bg_bus,
    "school_hall": bg_school_hall, "classroom": bg_classroom, "forest": bg_forest,
    "hospital": bg_hospital, "diner": bg_diner, "space": bg_space, "beach": bg_beach,
    "cabin": bg_cabin, "attic": bg_attic, "void": bg_void,
}


# --------------------------------------------------------------------------
# Characters
# --------------------------------------------------------------------------

def _bevel(d, box, fill, radius=12, outline=(10, 10, 14, 160)):
    x0, y0, x1, y1 = box
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    box = [x0, y0, x1, y1]
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=max(2, int(3 * SUPERSAMPLE)))
    light = _mix(fill, (255, 255, 255), 0.15)
    dark = _mix(fill, (0, 0, 0), 0.13)
    d.rounded_rectangle([x0 + 2, y0 + 2, x1 - 2, y0 + (y1 - y0) * 0.14], radius=radius, fill=light)
    d.rounded_rectangle([x0 + 2, y1 - (y1 - y0) * 0.09, x1 - 2, y1 - 2], radius=radius, fill=dark)


def draw_character(img, char, cx, feet_y, height, pose="idle", talking=False, flip=False,
                   emotion="neutral", rim=(255, 180, 120)):
    """Draw a blocky Roblox-style character standing at (cx, feet_y)."""
    h = height
    u = h / 420.0  # 420 design units tall
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    skin = _rgb(char["skin"])
    shirt = _rgb(char["shirt"])
    hair = _rgb(char["hair"])

    def X(x):
        # callers already multiply by u; adding u again would square the scale
        return cx + x

    # shadow
    sw = 96 * u
    sh = 20 * u
    d.ellipse([cx - sw, feet_y - sh, cx + sw, feet_y + sh * 0.6], fill=(0, 0, 0, 110))
    layer = layer.filter(ImageFilter.GaussianBlur(0.5))
    d = ImageDraw.Draw(layer)

    # legs
    leg_top = feet_y - 150 * u
    for side in (-1, 1):
        lx = X(side * 24 * u)
        _bevel(d, [lx - 22 * u, leg_top, lx + 22 * u, feet_y - 22 * u], (32, 32, 42), radius=10 * u)
        _bevel(d, [lx - 26 * u, feet_y - 24 * u, lx + 26 * u, feet_y], (14, 14, 20), radius=8 * u)
    # torso
    torso_top = feet_y - 300 * u
    _bevel(d, [X(-64 * u), torso_top, X(64 * u), leg_top + 8 * u], shirt, radius=16 * u)
    # collar / detail
    d.rectangle([X(-18 * u), torso_top, X(18 * u), torso_top + 22 * u], fill=_mix(shirt, (0, 0, 0), 0.18))
    d.rectangle([X(-40 * u), torso_top + 60 * u, X(40 * u), torso_top + 68 * u],
                fill=_mix(shirt, (255, 255, 255), 0.18))
    # arms
    arm_y = torso_top + 14 * u
    swing = 14 * u if pose == "shock" else 0
    for side in (-1, 1):
        ax = X(side * 84 * u)
        top = arm_y - (swing if side < 0 else 0)
        _bevel(d, [ax - 19 * u, top, ax + 19 * u, top + 132 * u], shirt, radius=12 * u)
        _bevel(d, [ax - 17 * u, top + 132 * u, ax + 17 * u, top + 158 * u], skin, radius=10 * u)
    # head
    head_h = 128 * u
    head_top = torso_top - head_h + 6 * u
    head_box = [X(-58 * u), head_top, X(58 * u), head_top + head_h]
    _bevel(d, head_box, skin, radius=26 * u)
    # ears
    for side in (-1, 1):
        d.rounded_rectangle([X(side * 60 * u) - 8 * u, head_top + 54 * u,
                             X(side * 60 * u) + 8 * u, head_top + 84 * u], radius=6 * u,
                            fill=_mix(skin, (0, 0, 0), 0.08))
    # hair
    hs = char.get("hairStyle", "bowl")
    if hs == "bowl":
        d.rounded_rectangle([X(-62 * u), head_top - 8 * u, X(62 * u), head_top + 34 * u],
                            radius=18 * u, fill=hair)
        d.rectangle([X(-64 * u), head_top + 6 * u, X(-53 * u), head_top + 58 * u], fill=hair)
        d.rectangle([X(53 * u), head_top + 6 * u, X(64 * u), head_top + 58 * u], fill=hair)
    elif hs == "spiky":
        d.rounded_rectangle([X(-58 * u), head_top - 6 * u, X(58 * u), head_top + 26 * u],
                            radius=12 * u, fill=hair)
        for i in range(5):
            x = X((-48 + i * 24) * u)
            d.polygon([(x - 14 * u, head_top), (x, head_top - 30 * u), (x + 14 * u, head_top)], fill=hair)
    elif hs == "long":
        d.rounded_rectangle([X(-64 * u), head_top - 6 * u, X(64 * u), head_top + 30 * u],
                            radius=18 * u, fill=hair)
        d.rounded_rectangle([X(-66 * u), head_top + 10 * u, X(-46 * u), head_top + 108 * u],
                            radius=12 * u, fill=hair)
        d.rounded_rectangle([X(46 * u), head_top + 10 * u, X(66 * u), head_top + 108 * u],
                            radius=12 * u, fill=hair)
    elif hs == "buzz":
        d.rounded_rectangle([X(-58 * u), head_top - 2 * u, X(58 * u), head_top + 22 * u],
                            radius=14 * u, fill=hair)
    elif hs == "curls":
        for i in range(6):
            cxx = X((-50 + i * 20) * u)
            r = 17 * u
            d.ellipse([cxx - r, head_top - r, cxx + r, head_top + r], fill=hair)
    elif hs == "cap":
        d.rounded_rectangle([X(-60 * u), head_top - 8 * u, X(60 * u), head_top + 30 * u],
                            radius=14 * u, fill=_rgb(char.get("accent", "#FF5A1F")))
        d.rectangle([X(-60 * u), head_top + 22 * u, X(78 * u), head_top + 32 * u],
                    fill=_rgb(char.get("accent", "#FF5A1F")))
    elif hs == "hood":
        d.rounded_rectangle([X(-70 * u), head_top - 12 * u, X(70 * u), head_top + 122 * u],
                            radius=30 * u, fill=_mix(shirt, (0, 0, 0), 0.25))
        d.ellipse([X(-50 * u), head_top + 18 * u, X(50 * u), head_top + 122 * u], fill=skin)
    elif hs == "beanie":
        d.rounded_rectangle([X(-60 * u), head_top - 10 * u, X(60 * u), head_top + 34 * u],
                            radius=16 * u, fill=_rgb(char.get("accent", "#FF5A1F")))
        d.rectangle([X(-60 * u), head_top + 26 * u, X(60 * u), head_top + 38 * u],
                    fill=_mix(_rgb(char.get("accent", "#FF5A1F")), (0, 0, 0), 0.2))

    # face
    eye_y = head_top + 68 * u
    eye_dx = 22 * u
    eye_w, eye_h = 12 * u, 16 * u
    if emotion == "scared":
        eye_h = 20 * u
    for side in (-1, 1):
        ex = X(side * eye_dx)
        d.rounded_rectangle([ex - eye_w / 2, eye_y, ex + eye_w / 2, eye_y + eye_h],
                            radius=5 * u, fill=(24, 20, 30))
        d.ellipse([ex - 2 * u, eye_y + 4 * u, ex + 3 * u, eye_y + 9 * u], fill=(255, 255, 255, 200))
    # brows
    brow = _mix(hair, (0, 0, 0), 0.32)
    for side in (-1, 1):
        bx = X(side * eye_dx)
        by = eye_y - 12 * u
        if emotion == "scared":
            d.line([(bx - 12 * u, by + 4 * u), (bx + 12 * u, by)], fill=brow, width=max(2, int(4 * u)))
        elif emotion == "angry":
            d.line([(bx - 12 * u, by), (bx + 12 * u, by + 6 * u)], fill=brow, width=max(2, int(4 * u)))
        else:
            d.line([(bx - 11 * u, by), (bx + 11 * u, by)], fill=brow, width=max(2, int(3 * u)))
    # mouth
    my = eye_y + 34 * u
    if talking:
        d.rounded_rectangle([X(-12 * u), my - 1 * u, X(12 * u), my + 13 * u], radius=6 * u,
                            fill=(58, 23, 30))
        d.rounded_rectangle([X(-8 * u), my + 7 * u, X(8 * u), my + 12 * u], radius=3 * u,
                            fill=(214, 112, 122))
        d.line([(X(-8 * u), my + 1 * u), (X(8 * u), my + 1 * u)], fill=(238, 226, 214),
               width=max(2, int(2 * u)))
    elif emotion == "sad":
        d.arc([X(-13 * u), my + 1 * u, X(13 * u), my + 19 * u], 200, 340, fill=(80, 40, 40),
              width=max(2, int(4 * u)))
    elif emotion == "scared":
        d.rounded_rectangle([X(-8 * u), my - 1 * u, X(8 * u), my + 12 * u], radius=5 * u,
                            fill=(50, 20, 26))
    else:
        d.arc([X(-12 * u), my - 4 * u, X(12 * u), my + 10 * u], 20, 160, fill=(90, 46, 44),
              width=max(2, int(3 * u)))
    # blush is opaque: drawing a translucent shape straight onto the RGBA
    # layer would punch a hole through the skin and show the background.
    blush = _mix(skin, (236, 118, 108), 0.30)
    for side in (-1, 1):
        d.ellipse([X(side * 40 * u) - 8 * u, eye_y + 23 * u, X(side * 40 * u) + 8 * u, eye_y + 34 * u],
                  fill=blush)

    # rim light
    rim_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim_layer)
    rd.rounded_rectangle([X(-60 * u), head_top, X(-50 * u), head_top + head_h * 0.7],
                         radius=8 * u, fill=(*rim, 40))
    rd.rounded_rectangle([X(-64 * u), torso_top, X(-56 * u), leg_top],
                         radius=8 * u, fill=(*rim, 30))
    rim_layer = rim_layer.filter(ImageFilter.GaussianBlur(3 * u))
    layer.alpha_composite(rim_layer)
    img.alpha_composite(layer)


# --------------------------------------------------------------------------
# Props
# --------------------------------------------------------------------------

def draw_prop(img, name, cx, cy, size, accent="#FFD23F", mood="mystery"):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    s = size
    col = _rgb(accent)
    # pedestal glow
    gl = glow_layer(img.size, lambda g: g.ellipse([cx - s * 1.5, cy - s * 1.5, cx + s * 1.5, cy + s * 1.5],
                                                  fill=(*col, 60)), int(s * 0.25))
    img.alpha_composite(gl)
    dark = (18, 16, 22)
    if name in ("key",):
        d.ellipse([cx - s * 0.45, cy - s * 0.5, cx + s * 0.05, cy], outline=col, width=int(s * 0.1))
        d.rectangle([cx, cy - s * 0.28, cx + s * 0.55, cy - s * 0.18], fill=col)
        d.rectangle([cx + s * 0.4, cy - s * 0.18, cx + s * 0.46, cy - s * 0.02], fill=col)
        d.rectangle([cx + s * 0.28, cy - s * 0.18, cx + s * 0.34, cy - s * 0.06], fill=col)
    elif name in ("letter", "book", "map", "photo"):
        d.polygon([(cx - s * 0.5, cy - s * 0.4), (cx + s * 0.5, cy - s * 0.5),
                   (cx + s * 0.5, cy + s * 0.4), (cx - s * 0.5, cy + s * 0.5)], fill=(240, 232, 214))
        d.line([(cx - s * 0.35, cy - s * 0.2), (cx + s * 0.35, cy - s * 0.25)], fill=(120, 110, 100), width=4)
        d.line([(cx - s * 0.35, cy), (cx + s * 0.3, cy - s * 0.05)], fill=(120, 110, 100), width=4)
        d.line([(cx - s * 0.35, cy + s * 0.2), (cx + s * 0.15, cy + s * 0.16)], fill=(120, 110, 100), width=4)
    elif name == "clock":
        d.ellipse([cx - s * 0.45, cy - s * 0.45, cx + s * 0.45, cy + s * 0.45], fill=(230, 222, 206),
                  outline=col, width=int(s * 0.08))
        d.line([(cx, cy), (cx, cy - s * 0.3)], fill=dark, width=int(s * 0.05))
        d.line([(cx, cy), (cx + s * 0.22, cy + s * 0.1)], fill=dark, width=int(s * 0.05))
    elif name in ("door", "gate"):
        w = s * 0.62
        h = s * 1.35
        d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2],
                            radius=int(s * 0.03), fill=(46, 32, 26),
                            outline=col, width=max(3, int(s * 0.05)))
        for py in (-0.32, 0.06):
            d.rectangle([cx - w * 0.34, cy + h * py, cx + w * 0.34, cy + h * (py + 0.22)],
                        outline=_mix(_rgb("#2E201A"), col, 0.15), width=max(2, int(s * 0.02)))
        d.ellipse([cx + w * 0.26, cy + h * 0.02, cx + w * 0.26 + s * 0.09, cy + h * 0.02 + s * 0.09],
                  fill=col)
        # light spilling under the door
        d.rectangle([cx - w * 0.55, cy + h / 2, cx + w * 0.55, cy + h / 2 + s * 0.06],
                    fill=(*col, 120))
    elif name == "mirror":
        d.rounded_rectangle([cx - s * 0.35, cy - s * 0.5, cx + s * 0.35, cy + s * 0.5], radius=int(s * 0.3),
                            fill=(40, 50, 66), outline=col, width=int(s * 0.07))
        d.polygon([(cx - s * 0.2, cy + s * 0.3), (cx + s * 0.15, cy - s * 0.35),
                   (cx + s * 0.28, cy - s * 0.2), (cx - s * 0.05, cy + s * 0.4)], fill=(120, 150, 180, 140))
    elif name == "doll":
        d.ellipse([cx - s * 0.22, cy - s * 0.5, cx + s * 0.22, cy - s * 0.06], fill=(236, 210, 190))
        d.rounded_rectangle([cx - s * 0.2, cy - s * 0.06, cx + s * 0.2, cy + s * 0.42], radius=int(s * 0.1),
                            fill=(180, 60, 70))
        d.ellipse([cx - s * 0.12, cy - s * 0.36, cx - s * 0.04, cy - s * 0.28], fill=dark)
        d.ellipse([cx + s * 0.04, cy - s * 0.36, cx + s * 0.12, cy - s * 0.28], fill=dark)
    elif name == "phone":
        d.rounded_rectangle([cx - s * 0.26, cy - s * 0.5, cx + s * 0.26, cy + s * 0.5], radius=int(s * 0.08),
                            fill=(20, 20, 28), outline=col, width=int(s * 0.04))
        d.rounded_rectangle([cx - s * 0.2, cy - s * 0.42, cx + s * 0.2, cy + s * 0.36], radius=int(s * 0.04),
                            fill=(60, 120, 150))
    elif name == "crown":
        d.polygon([(cx - s * 0.45, cy + s * 0.3), (cx - s * 0.45, cy - s * 0.2),
                   (cx - s * 0.2, cy + s * 0.05), (cx, cy - s * 0.35),
                   (cx + s * 0.2, cy + s * 0.05), (cx + s * 0.45, cy - s * 0.2),
                   (cx + s * 0.45, cy + s * 0.3)], fill=col)
    elif name in ("jar", "box", "lunchbox", "backpack"):
        d.rounded_rectangle([cx - s * 0.32, cy - s * 0.32, cx + s * 0.32, cy + s * 0.4], radius=int(s * 0.08),
                            fill=(120, 90, 60), outline=col, width=int(s * 0.05))
        d.rectangle([cx - s * 0.34, cy - s * 0.4, cx + s * 0.34, cy - s * 0.28], fill=(160, 120, 80))
    else:
        # generic glowing mystery object
        pts = []
        for i in range(6):
            ang = math.pi / 3 * i + 0.3
            pts.append((cx + math.cos(ang) * s * 0.42, cy + math.sin(ang) * s * 0.42))
        d.polygon(pts, fill=(40, 40, 54), outline=col)
        d.polygon([(p[0], p[1]) for p in pts[:3]] + [(cx, cy)], fill=(70, 70, 90))
    # particles
    rng = random.Random(name)
    for _ in range(18):
        a = rng.uniform(0, math.tau)
        r = rng.uniform(0.55, 1.3) * s
        px, py = cx + math.cos(a) * r, cy + math.sin(a) * r * 0.8
        pr = rng.uniform(2, 5) * SUPERSAMPLE
        d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*col, rng.randint(60, 180)))
    img.alpha_composite(layer)


# --------------------------------------------------------------------------
# Cards
# --------------------------------------------------------------------------

def _tracked_text(d, xy, text, font, fill, tracking=0, anchor_center=False):
    x, y = xy
    widths = [d.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    if anchor_center:
        x -= total / 2
    for ch, w in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += w + tracking
    return total


def title_card(title: str, genre: str, seed: int) -> Image.Image:
    rng = random.Random(seed)
    m = MOODS.get(genre, MOODS["mystery"])
    img = gradient((SW, SH), (m["sky"][0], m["sky"][1], m["sky"][0])).convert("RGBA")
    d = ImageDraw.Draw(img)
    _stars(d, rng, 120, SW, SH, 0.9)
    # vignette
    vig = Image.new("L", (SW, SH), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-SW * 0.3, -SH * 0.15, SW * 1.3, SH * 1.15], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(120))
    dark = Image.new("RGBA", (SW, SH), (0, 0, 0, 210))
    img = Image.composite(img, dark, vig).convert("RGBA")
    d = ImageDraw.Draw(img)

    # logo mark
    cx, cy = SW * 0.5, SH * 0.28
    r = 62 * SUPERSAMPLE
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_rgb(m["light"]))
    d.ellipse([cx - r * 0.52, cy - r * 0.52, cx + r * 0.52, cy + r * 0.52], fill=(15, 14, 19))
    d.ellipse([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2], fill=_rgb(m["light"]))

    tag = genre.upper() + "  ·  A SUBANIMATIONS STORY"
    tf = _font(FONT_BOLD, int(30 * SUPERSAMPLE))
    tw = _tracked_text(d, (cx, cy + 110 * SUPERSAMPLE), tag, tf, (255, 255, 255, 170), 6 * SUPERSAMPLE,
                       anchor_center=True)

    # title, wrapped
    words = title.upper().split()
    lines, line = [], ""
    max_w = SW * 0.82
    f = _font(FONT_BLACK, int(118 * SUPERSAMPLE))
    for w in words:
        test = (line + " " + w).strip()
        if d.textlength(test, font=f) <= max_w or not line:
            line = test
        else:
            lines.append(line)
            line = w
    lines.append(line)
    total_h = len(lines) * 132 * SUPERSAMPLE
    y = SH * 0.5 - total_h / 2
    for ln in lines:
        _tracked_text(d, (cx, y), ln, f, (246, 243, 238), -2 * SUPERSAMPLE, anchor_center=True)
        y += 132 * SUPERSAMPLE
    # underline
    d.rounded_rectangle([cx - 90 * SUPERSAMPLE, y + 26 * SUPERSAMPLE, cx + 90 * SUPERSAMPLE,
                         y + 36 * SUPERSAMPLE], radius=6, fill=_rgb(m["light"]))
    return img.convert("RGB")


def outro_card(code: str, url: str, genre: str) -> Image.Image:
    m = MOODS.get(genre, MOODS["mystery"])
    img = gradient((SW, SH), ("#0F0E12", "#171319", "#0B0A0E")).convert("RGBA")
    d = ImageDraw.Draw(img)
    cx = SW * 0.5
    r = 78 * SUPERSAMPLE
    cy = SH * 0.36
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_rgb(m["light"]))
    d.ellipse([cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy + r * 0.5], fill=(15, 14, 18))
    d.polygon([(cx - 18 * SUPERSAMPLE, cy - 32 * SUPERSAMPLE), (cx + 38 * SUPERSAMPLE, cy),
               (cx - 18 * SUPERSAMPLE, cy + 32 * SUPERSAMPLE)], fill=_rgb(m["light"]))
    f1 = _font(FONT_BLACK, int(82 * SUPERSAMPLE))
    _tracked_text(d, (cx, SH * 0.44), "MADE WITH", f1, (246, 243, 238), 2 * SUPERSAMPLE, anchor_center=True)
    f2 = _font(FONT_BLACK, int(112 * SUPERSAMPLE))
    _tracked_text(d, (cx, SH * 0.49), "SUBANIMATIONS", f2, _rgb(m["light"]), 2 * SUPERSAMPLE, anchor_center=True)
    f3 = _font(FONT_BOLD, int(44 * SUPERSAMPLE))
    _tracked_text(d, (cx, SH * 0.58), "TYPE IT. FILM IT. POST IT.", f3, (200, 196, 206),
                  4 * SUPERSAMPLE, anchor_center=True)
    # code chip
    chip = [SW * 0.24, SH * 0.66, SW * 0.76, SH * 0.72]
    d.rounded_rectangle(chip, radius=int(30 * SUPERSAMPLE), fill=(30, 28, 36),
                        outline=(60, 56, 68), width=3)
    f4 = _font(FONT_BOLD, int(40 * SUPERSAMPLE))
    _tracked_text(d, (cx, SH * 0.676), "VIDEO CODE", f4, (150, 146, 158), 3 * SUPERSAMPLE, anchor_center=True)
    f5 = _font(FONT_BLACK, int(58 * SUPERSAMPLE))
    _tracked_text(d, (cx, SH * 0.687), code, f5, (246, 243, 238), 8 * SUPERSAMPLE, anchor_center=True)
    f6 = _font(FONT_BOLD, int(34 * SUPERSAMPLE))
    _tracked_text(d, (cx, SH * 0.78), url, f6, (255, 138, 30), 2 * SUPERSAMPLE, anchor_center=True)
    return img.convert("RGB")


def watermark_image() -> Image.Image:
    w, h = int(SW * 0.34), int(120 * SUPERSAMPLE)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w, h], radius=int(18 * SUPERSAMPLE), fill=(0, 0, 0, 90))
    r = 20 * SUPERSAMPLE
    cx, cy = 30 * SUPERSAMPLE, h / 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 90, 31, 235))
    d.ellipse([cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy + r * 0.5], fill=(0, 0, 0, 200))
    f = _font(FONT_BOLD, int(34 * SUPERSAMPLE))
    d.text((60 * SUPERSAMPLE, h / 2 - 20 * SUPERSAMPLE), "SUBANIMATIONS", font=f, fill=(255, 255, 255, 230))
    return img


# --------------------------------------------------------------------------
# Shot rendering
# --------------------------------------------------------------------------

def _shot_scale(shot: str) -> tuple[float, float]:
    """(character height as a fraction of SH, feet y as a fraction of SH)."""
    return {
        "wide": (0.34, 0.94),
        "medium": (0.62, 1.00),
        "close": (0.96, 1.31),
        "low": (0.66, 1.00),
        "insert": (0.0, 0.9),
    }[shot]


def _emotion(mood: str, beat: int) -> str:
    if mood == "horror":
        return "scared" if beat >= 3 else "neutral"
    if mood == "heartfelt":
        return "sad" if beat >= 5 else "neutral"
    if mood == "epic":
        return "angry" if beat in (3, 4) else "neutral"
    if mood == "comedy":
        return "neutral"
    return "scared" if beat >= 5 else "neutral"


def render_shot(story: dict, line: dict, index: int, seed: int) -> tuple[Image.Image, Image.Image, dict]:
    """Render background and foreground plates for one shot."""
    shot = line["shot"]
    setting = shot["setting"]
    mood = story.get("mood", "mystery")
    rng = random.Random(f"{seed}-{index}")
    builder = BG_BUILDERS.get(setting, bg_street)
    bg, floor_y = builder(rng, mood, LOCATION_TIME.get(setting, "night"))

    fg = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    cast = story.get("cast") or []
    present = [i for i in shot.get("cast", []) if i < len(cast)]
    emotion = _emotion(mood, shot.get("beat", 0))
    talking = line.get("kind") == "dialogue"

    if shot["shot"] == "insert":
        accent = {"horror": "#FF3B30", "mystery": "#FFD23F", "heartfelt": "#FFC98A",
                  "comedy": "#FFD23F", "epic": "#FF8A1E"}.get(mood, "#FFD23F")
        draw_prop(fg, shot.get("prop") or story.get("object", "key"), SW * 0.5, SH * 0.56,
                  SH * 0.30, accent, mood)
    else:
        height_frac, feet_frac = _shot_scale(shot["shot"])
        height = SH * height_frac
        feet = SH * feet_frac
        if shot["shot"] in ("wide", "low"):
            if len(present) >= 2:
                slots = [0.34, 0.66] if len(present) == 2 else [0.26, 0.5, 0.74]
                for n, ci in enumerate(present[:3]):
                    h = height * (0.94 if n else 1.0)
                    draw_character(fg, cast[ci], SW * slots[n], feet - (0 if n else 10 * SUPERSAMPLE),
                                   h, pose="idle", talking=talking and ci == shot.get("focus", 0),
                                   flip=n % 2 == 1, emotion=emotion, rim=_rgb(MOODS[mood]["light"]))
            else:
                ci = present[0] if present else 0
                draw_character(fg, cast[ci] if cast else _fallback_char(), SW * 0.5, feet, height,
                               talking=talking, emotion=emotion, rim=_rgb(MOODS[mood]["light"]))
        else:
            ci = present[0] if present else shot.get("focus", 0)
            char = cast[ci] if ci < len(cast) else _fallback_char()
            # keep close-ups centred on the face
            draw_character(fg, char, SW * 0.5, feet, height, talking=talking,
                           emotion=emotion, rim=_rgb(MOODS[mood]["light"]))

    # grade: tinted overlay + haze
    tint = Image.new("RGBA", (SW, SH), (*_rgb(MOODS[mood]["haze"]), 26))
    bg = Image.alpha_composite(bg, tint)
    return bg.convert("RGB"), fg, {"floor": floor_y}


LOCATION_TIME = {
    "street": "night", "bedroom": "night", "basement": "night", "bus": "dusk",
    "school_hall": "day", "classroom": "day", "forest": "dusk", "hospital": "night",
    "diner": "night", "space": "night", "beach": "dusk", "cabin": "night",
    "attic": "night", "void": "night",
}


def _fallback_char() -> dict:
    return {"name": "Kid", "role": "kid", "skin": "#E0AC7E", "shirt": "#3E6BB5",
            "hair": "#2B1B12", "hairStyle": "bowl", "accent": "#FF5A1F"}


def poster(story: dict, code: str) -> Image.Image:
    """Vertical cover for the video card."""
    mood = story.get("mood", "mystery")
    m = MOODS.get(mood, MOODS["mystery"])
    img = title_card(story.get("title", "Untitled"), mood, 7).resize((WIDTH, HEIGHT), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    f = _font(FONT_BOLD, 34)
    d.text((48, HEIGHT - 96), "subanimations.com  ·  " + code, font=f, fill=(255, 255, 255, 210))
    return img

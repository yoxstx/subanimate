"""Procedural score and sound design.

Generates a mood-matched music bed plus cut whooshes, a riser and a twist hit,
then writes a 44.1 kHz stereo WAV. No samples, no licensing.
"""
from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 44100

MOOD_KEYS = {
    # root midi note, scale degrees for the pad, tempo, character
    "horror":    {"root": 45, "prog": [0, 1, 0, 6], "bpm": 74, "bright": 0.15, "drive": 0.3},
    "mystery":   {"root": 48, "prog": [0, 5, 3, 7], "bpm": 88, "bright": 0.35, "drive": 0.35},
    "heartfelt": {"root": 50, "prog": [0, 4, 5, 3], "bpm": 72, "bright": 0.5, "drive": 0.2},
    "comedy":    {"root": 52, "prog": [0, 7, 5, 9], "bpm": 112, "bright": 0.8, "drive": 0.45},
    "epic":      {"root": 43, "prog": [0, 3, 5, 7], "bpm": 96, "bright": 0.45, "drive": 0.6},
}

MINOR = [0, 2, 3, 5, 7, 8, 10]
MAJOR = [0, 2, 4, 5, 7, 9, 11]


def midi_hz(note: float) -> float:
    return 440.0 * (2 ** ((note - 69) / 12))


def _env(n: int, attack: float, decay: float, sr: int = SR) -> np.ndarray:
    a = max(1, int(attack * sr))
    d = max(1, int(decay * sr))
    env = np.ones(n, dtype=np.float32)
    env[:min(a, n)] = np.linspace(0, 1, min(a, n), dtype=np.float32)
    if d < n:
        env[-d:] *= np.linspace(1, 0, d, dtype=np.float32)
    return env


def pad(freq: float, dur: float, bright: float = 0.3, detune: float = 0.004) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    out = np.zeros(n, dtype=np.float32)
    for mult, amp in ((1, 1.0), (2, 0.32 * bright), (3, 0.14 * bright), (4, 0.07 * bright)):
        for d in (-detune, 0.0, detune):
            out += (amp / 3) * np.sin(2 * math.pi * freq * mult * (1 + d) * t).astype(np.float32)
    # slow movement
    lfo = 1 + 0.06 * np.sin(2 * math.pi * 0.17 * t + freq)
    out *= lfo
    return out * _env(n, min(1.6, dur * 0.35), min(2.2, dur * 0.45))


def pluck(freq: float, dur: float, bright: float = 0.5) -> np.ndarray:
    """Simple Karplus-Strong string."""
    n = int(dur * SR)
    size = max(2, int(SR / freq))
    rng = np.random.default_rng(int(freq * 1000) % 2**32)
    buf = (rng.random(size) * 2 - 1).astype(np.float32)
    out = np.zeros(n, dtype=np.float32)
    idx = 0
    damp = 0.994 - (1 - bright) * 0.012
    for i in range(n):
        cur = buf[idx]
        nxt = buf[(idx + 1) % size]
        out[i] = cur
        buf[idx] = damp * 0.5 * (cur + nxt)
        idx = (idx + 1) % size
    return out * _env(n, 0.004, dur * 0.9)


def sub(freq: float, dur: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    out = np.sin(2 * math.pi * freq * t) + 0.25 * np.sin(2 * math.pi * freq * 0.5 * t)
    return (out * _env(n, 0.02, dur * 0.5)).astype(np.float32)


def kick(dur: float = 0.34, punch: float = 1.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    freq = 118 * np.exp(-t * 22) + 42
    phase = 2 * math.pi * np.cumsum(freq) / SR
    body = np.sin(phase).astype(np.float32)
    click = (np.random.default_rng(3).random(n).astype(np.float32) * 2 - 1) * np.exp(-t * 220) * 0.35
    return (body * np.exp(-t * 7) * punch + click).astype(np.float32)


def hat(dur: float = 0.09) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = np.random.default_rng(11).random(n).astype(np.float32) * 2 - 1
    noise = np.diff(noise, prepend=0)  # brighten
    return (noise * np.exp(-t * 55) * 0.5).astype(np.float32)


def whoosh(dur: float = 0.55) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = np.random.default_rng(21).random(n).astype(np.float32) * 2 - 1
    # fake band-pass sweep by modulating a resonant comb
    sweep = np.sin(2 * math.pi * (180 + 1600 * (t / dur) ** 2) * t)
    out = noise * (0.35 + 0.65 * np.abs(sweep)) * np.exp(-((t - dur * 0.45) ** 2) / (2 * (dur * 0.22) ** 2))
    return out.astype(np.float32) * 0.5


def boom(dur: float = 1.6) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    freq = 64 * np.exp(-t * 2.2) + 26
    phase = 2 * math.pi * np.cumsum(freq) / SR
    out = np.sin(phase) * np.exp(-t * 2.1)
    noise = np.random.default_rng(5).random(n).astype(np.float32) * 2 - 1
    out += noise * np.exp(-t * 9) * 0.18
    return (out * 0.9).astype(np.float32)


def riser(dur: float = 1.8) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = np.random.default_rng(31).random(n).astype(np.float32) * 2 - 1
    tone = np.sin(2 * math.pi * (120 + 900 * (t / dur) ** 2) * t)
    env = (t / dur) ** 2
    return ((noise * 0.4 + tone * 0.3) * env).astype(np.float32)


class Track:
    def __init__(self, seconds: float):
        self.n = int(seconds * SR) + SR
        self.left = np.zeros(self.n, dtype=np.float32)
        self.right = np.zeros(self.n, dtype=np.float32)

    def add(self, clip: np.ndarray, at: float, gain: float = 1.0, pan: float = 0.0):
        i = int(at * SR)
        if i >= self.n or i < 0:
            return
        clip = clip[: self.n - i] * gain
        l = clip * (1 - max(0, pan) * 0.6)
        r = clip * (1 + min(0, pan) * 0.6)
        self.left[i:i + len(clip)] += l
        self.right[i:i + len(clip)] += r

    def write(self, path: Path):
        mix = np.stack([self.left, self.right], axis=1)
        peak = float(np.max(np.abs(mix))) or 1.0
        mix = mix / peak * 0.72
        # gentle limiter
        mix = np.tanh(mix * 1.1) * 0.9
        data = (mix * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(data.tobytes())


def build_score(seconds: float, mood: str, cuts: list[float], twist_at: float, out: Path) -> Path:
    cfg = MOOD_KEYS.get(mood, MOOD_KEYS["mystery"])
    rng = np.random.default_rng(abs(hash((mood, round(seconds, 1)))) % 2**32)
    track = Track(seconds + 0.5)
    scale = MINOR if mood in ("horror", "mystery", "epic") else MAJOR
    root = cfg["root"]
    bpm = cfg["bpm"]
    beat = 60 / bpm
    bar = beat * 4

    # pads, one chord per bar, changing through the progression
    t = 0.0
    bar_i = 0
    while t < seconds:
        deg = cfg["prog"][bar_i % len(cfg["prog"])]
        chord_root = root + scale[deg % len(scale)] + 12 * (deg // len(scale))
        notes = [chord_root, chord_root + 3 if mood in ("horror", "mystery") else chord_root + 4,
                 chord_root + 7, chord_root + 10]
        for j, note in enumerate(notes):
            clip = pad(midi_hz(note), min(bar * 1.15, seconds - t + 0.8), cfg["bright"])
            track.add(clip, t, 0.16 if j == 0 else 0.09, pan=(-0.3 + 0.2 * j))
        # sub root
        track.add(sub(midi_hz(chord_root - 12), bar * 0.9), t, 0.22)
        t += bar
        bar_i += 1

    # sparse plucks / melody
    step = beat / 2
    t = beat
    while t < seconds - 0.6:
        if rng.random() < 0.55:
            deg = int(rng.choice([0, 2, 4, 5, 7]))
            note = root + 24 + scale[deg % len(scale)]
            track.add(pluck(midi_hz(note), 0.9, cfg["bright"]), t, 0.09,
                      pan=float(rng.uniform(-0.4, 0.4)))
        t += step * 2

    # percussion
    if mood in ("comedy", "epic", "mystery"):
        t = 0.0
        while t < seconds:
            track.add(kick(0.34, 0.8), t, 0.18)
            if mood != "mystery":
                track.add(kick(0.28, 0.5), t + beat * 2, 0.1)
            t += bar
        t = 0.0
        while t < seconds:
            track.add(hat(0.07), t, 0.05, pan=0.25)
            track.add(hat(0.05), t + beat * 0.5, 0.03, pan=-0.25)
            t += beat

    # sound design
    track.add(riser(1.9), max(0.0, cuts[0] - 1.9 if cuts else 0.2), 0.22)
    for c in cuts[1:]:
        track.add(whoosh(0.6), max(0.0, c - 0.35), 0.16, pan=0.15 if int(c) % 2 else -0.15)
    if twist_at > 0:
        track.add(boom(2.0), max(0.0, twist_at - 0.15), 0.35)
    # tail whoosh into the outro
    track.add(whoosh(0.8), max(0.0, seconds - 2.2), 0.18)

    # fades
    fade_in = int(0.6 * SR)
    fade_out = int(1.6 * SR)
    ramp_in = np.linspace(0, 1, fade_in, dtype=np.float32)
    track.left[:fade_in] *= ramp_in
    track.right[:fade_in] *= ramp_in
    ramp_out = np.linspace(1, 0, fade_out, dtype=np.float32)
    track.left[-fade_out:] *= ramp_out
    track.right[-fade_out:] *= ramp_out

    track.write(out)
    return out

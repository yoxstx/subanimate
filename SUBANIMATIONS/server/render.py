"""Render pipeline: script -> voices -> art -> motion -> captions -> MP4.

The pipeline is split in two parts:
  * ``prepare()`` records narration and turns the story into a shot timeline.
  * ``assemble()`` takes a picture-locked video (rendered plates or frames
    recorded inside Roblox Studio), mixes the score, burns captions and writes
    the clean master, the final MP4 and the editor project.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont

from . import editor, music, scenes, voices
from .config import (
    FFMPEG, FONTS, FPS, FRAMES, HEIGHT, MIN_SHOT, SHOT_LEAD, SHOT_TAIL,
    SUPERSAMPLE, VIDEOS, WIDTH,
)

SR = 44100
INTRO = 1.5
OUTRO = 2.3

# Pipeline steps shown on the website. Keys match the stage text the renderer
# reports; the frontend uses the percentages to animate the live checklist.
STEPS = [
    {"key": "script", "label": "Reading your script", "at": 0.03},
    {"key": "angles", "label": "Getting the camera angles", "at": 0.06},
    {"key": "voice", "label": "Recording the voiceover", "at": 0.10},
    {"key": "audio", "label": "Adding audio & music", "at": 0.27},
    {"key": "scenes", "label": "Building the scenes", "at": 0.36},
    {"key": "film", "label": "Filming shot by shot", "at": 0.48},
    {"key": "subtitles", "label": "Adding subtitles", "at": 0.81},
    {"key": "render", "label": "Rendering the final cut", "at": 0.84},
    {"key": "pack", "label": "Packing your download", "at": 0.98},
]


def _run(cmd: list[str], timeout: int = 300, cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)


def _run_progress(cmd: list[str], duration: float, on_progress, timeout: int = 900,
                  cwd: str | None = None) -> None:
    """Run ffmpeg and report real encode progress from ``-progress pipe:1``."""
    full = [cmd[0], "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            cwd=cwd, encoding="utf-8", errors="replace")
    last = -1.0
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.strip()
            if not line or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key in ("out_time_us", "out_time_ms"):
                try:
                    secs = float(value) / 1_000_000.0
                except ValueError:
                    continue
                frac = max(0.0, min(1.0, secs / max(0.1, duration)))
                if frac - last >= 0.01 or frac >= 1.0:
                    last = frac
                    try:
                        on_progress(frac)
                    except Exception:
                        pass
        proc.wait(timeout=timeout)
        stderr = proc.stderr.read() if proc.stderr else ""
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {(stderr or '')[-900:]}")


def _decode(path: Path, sr: int = SR) -> np.ndarray:
    res = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
        capture_output=True, timeout=120,
    )
    if res.returncode != 0:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def _write_wav(path: Path, stereo: np.ndarray) -> None:
    stereo = np.asarray(stereo, dtype=np.float32)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=1)
    peak = float(np.max(np.abs(stereo))) or 1.0
    if peak > 0.98:
        stereo = stereo / peak * 0.98
    data = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(data.tobytes())


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 1 or x.size == 0:
        return x
    n = min(n, x.size)
    csum = np.cumsum(x, dtype=np.float64)
    out = np.empty(x.size, dtype=np.float64)
    out[:n] = csum[:n] / np.arange(1, n + 1)
    out[n:] = (csum[n:] - csum[:-n]) / n
    return out.astype(np.float32)


def _font_family() -> str:
    try:
        f = ImageFont.truetype(str(FONTS / "Poppins-Black.ttf"), 40)
        return f.getname()[0]
    except Exception:
        return "Poppins"


def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


ASS_HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{{family}},96,&H00FFFFFF,&H0000D2FF,&H00101010,&H90000000,0,0,0,0,100,100,1,0,1,9,3,2,80,80,330,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def caption_chunks(segments: list[dict]) -> list[dict]:
    """Break word-timed segments into 3-word caption cards."""
    chunks: list[dict] = []
    for seg in segments:
        words = [w for w in seg.get("words", []) if w.get("text", "").strip()]
        if not words:
            continue
        grouped, cur = [], []
        for w in words:
            cur.append(w)
            text = " ".join(x["text"] for x in cur)
            if len(cur) >= 3 or len(text) > 17:
                grouped.append(cur)
                cur = []
        if cur:
            grouped.append(cur)
        for ci, chunk in enumerate(grouped):
            chunk_start = max(seg["start"], chunk[0]["start"])
            chunk_end = chunk[-1]["end"]
            if ci + 1 < len(grouped):
                chunk_end = max(chunk_end, min(grouped[ci + 1][0]["start"], chunk[-1]["end"] + 0.55))
            chunks.append({
                "start": round(float(chunk_start), 3),
                "end": round(float(max(chunk_end, chunk_start + 0.2)), 3),
                "text": " ".join(str(w["text"]).strip() for w in chunk),
                "words": chunk,
            })
    return chunks


def build_captions(segments: list[dict], path: Path) -> None:
    """segments: [{start, end, words:[{text,start,end}]}] with absolute times."""
    family = _font_family()
    header = ASS_HEADER.format(family=family)
    events = []
    for seg in segments:
        words = [w for w in seg.get("words", []) if w.get("text", "").strip()]
        if not words:
            continue
        chunks, cur = [], []
        for w in words:
            cur.append(w)
            text = " ".join(x["text"] for x in cur)
            if len(cur) >= 3 or len(text) > 17:
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
        for ci, chunk in enumerate(chunks):
            chunk_start = max(seg["start"], chunk[0]["start"])
            chunk_end = chunk[-1]["end"]
            if ci + 1 < len(chunks):
                chunk_end = max(chunk_end, min(chunks[ci + 1][0]["start"], chunk[-1]["end"] + 0.55))
            for wi, word in enumerate(chunk):
                w_start = max(seg["start"], word["start"])
                w_end = word["end"]
                if wi + 1 < len(chunk):
                    w_end = max(w_end, min(chunk[wi + 1]["start"], word["end"] + 0.5))
                w_end = min(w_end, chunk_end + 0.1)
                if w_end - w_start < 0.12:
                    w_end = w_start + 0.12
                parts = []
                for x in chunk:
                    raw = _ass_escape(x["text"].strip()).upper()
                    if x is word:
                        parts.append(r"{\c&H3FD2FF&\fscx106\fscy106}" + raw + r"{\c&HFFFFFF&\fscx100\fscy100}")
                    else:
                        parts.append(raw)
                text = " ".join(parts)
                text = r"{\fad(60,40)}" + text
                events.append(
                    f"Dialogue: 0,{_ass_time(w_start)},{_ass_time(w_end)},Cap,,0,0,0,,{text}"
                )
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _composite_shot(story: dict, line: dict, idx: int, seed: int, out: Path) -> Path:
    bg, fg, _ = scenes.render_shot(story, line, idx, seed)
    comp = Image.alpha_composite(bg.convert("RGBA"), fg)
    arr = np.asarray(comp.convert("RGB")).astype(np.float32) / 255.0
    lum = arr.mean(axis=2, keepdims=True)
    arr = arr * (0.9 + 0.2 * lum)
    arr[..., 2] *= 1.03
    arr[..., 0] *= 1.02
    comp = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))
    comp.save(out, quality=95)
    return out


def _clip_from_image(img: Path, dur: float, out: Path, zoom_dir: int, zoom_amount: float = 0.10,
                     fast: bool = False) -> Path:
    frames = max(2, int(round(dur * FPS)))
    zmax = 1.0 + zoom_amount
    xexpr = "iw/2-(iw/zoom/2)" if zoom_dir == 0 else (
        f"(iw/2-(iw/zoom/2))+(iw*0.012*on/{frames})" if zoom_dir > 0 else
        f"(iw/2-(iw/zoom/2))-(iw*0.012*on/{frames})"
    )
    yexpr = f"(ih*0.52-(ih/zoom*0.52))-(ih*0.006*on/{frames})"
    vf = (
        f"scale={int(WIDTH*SUPERSAMPLE)}:{int(HEIGHT*SUPERSAMPLE)}:flags=lanczos,"
        f"zoompan=z='min(1.0+{zoom_amount:.3f}*on/{frames},{zmax:.3f})':x='{xexpr}':y='{yexpr}'"
        f":d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p"
    )
    cmd = [
        FFMPEG, "-y", "-v", "error", "-i", str(img),
        "-vf", vf, "-r", str(FPS), "-frames:v", str(frames),
        "-c:v", "libx264", "-preset", "ultrafast" if fast else "veryfast",
        "-crf", "24" if fast else "19",
        "-pix_fmt", "yuv420p", "-an", str(out),
    ]
    res = _run(cmd, timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg shot failed: {res.stderr[-500:]}")
    return out


def _concat(clips: list[Path], out: Path) -> Path:
    listfile = out.with_suffix(".txt")
    listfile.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    res = _run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listfile),
                "-c", "copy", str(out)], timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"concat failed: {res.stderr[-500:]}")
    return out


def _report(progress, pct: float, stage: str) -> None:
    if not progress:
        return
    try:
        progress(max(0.0, min(1.0, float(pct))), stage)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Step 1: narration + timeline
# ---------------------------------------------------------------------------

def prepare(story: dict, voice_id: str, progress=None, ranges: dict | None = None) -> dict:
    """Synthesize narration and work out the shot timeline.

    Returns a JSON-serialisable plan used by both the plate renderer and the
    Roblox Studio capture flow.
    """
    r = {"angles": 0.06, "voice_start": 0.10, "voice_end": 0.26}
    if ranges:
        r.update(ranges)
    _report(progress, r["angles"], "Getting the camera angles")

    lines = story.get("lines") or []
    if not lines:
        raise RuntimeError("The script has no lines to film.")

    # Every distinct speaker gets their own voice (two narrators/characters are
    # allowed, they just take turns line by line).
    variants = voices.assign_speakers(lines, voice_id)

    def speak(item):
        idx, line = item
        try:
            key = voices.speaker_key(line)
            variant = variants.get(key, 0) if key else 0
            path, words, dur = voices.synthesize(line["text"], voice_id,
                                                 speaker=line.get("speaker", "narrator"),
                                                 variant=variant)
            return idx, str(path), words, dur
        except Exception as exc:
            print(f"[render] tts failed for line {idx}: {exc}")
            return idx, None, [], 0

    results: dict[int, tuple] = {}
    total_lines = len(lines)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(speak, item) for item in enumerate(lines)]
        for done, fut in enumerate(as_completed(futures), start=1):
            idx, path, words, dur = fut.result()
            results[idx] = (idx, path, words, dur)
            pct = r["voice_start"] + (r["voice_end"] - r["voice_start"]) * done / total_lines
            _report(progress, pct, f"Recording narration · line {done} of {total_lines}")

    # Second pass: any line the voice service skipped gets one more calm try.
    for idx, line in enumerate(lines):
        if results.get(idx, (None, None))[1]:
            continue
        _report(progress, r["voice_end"], f"Retrying narration line {idx + 1} of {total_lines}")
        _, path, words, dur = speak((idx, line))
        if path:
            results[idx] = (idx, path, words, dur)

    if not any(results.get(i, (None, None))[1] for i in range(total_lines)):
        raise RuntimeError("Voice synthesis failed. Check the network connection and try again.")

    shots = []
    cursor = INTRO
    for idx, line in enumerate(lines):
        _, mp3, words, dur_ms = results[idx]
        speech = max(0.6, dur_ms / 1000.0) if mp3 else max(1.0, len(line["text"].split()) / 2.6)
        # One speaker at a time: a shot is always at least as long as its own
        # narration plus lead-in/tail silence. Capping the slot (the old
        # MAX_SHOT clamp) let the next line start while this one was still
        # talking, so two voices overlapped with unrelated parts of the story.
        dur = max(MIN_SHOT, SHOT_LEAD + speech + SHOT_TAIL)
        shots.append({
            "index": idx,
            "start": round(cursor, 4),
            "duration": round(dur, 4),
            "line_start": round(cursor + SHOT_LEAD, 4),
            "speech": round(speech, 4),
            "mp3": mp3,
            "words": words or [],
        })
        cursor += dur
    body_duration = cursor - INTRO
    total = cursor + OUTRO
    seed = story.get("seed") or abs(hash(story.get("prompt", ""))) % 100000
    return {
        "voice": voice_id,
        "shots": shots,
        "intro": INTRO,
        "outro": OUTRO,
        "body_duration": round(body_duration, 4),
        "total": round(total, 4),
        "seed": seed,
        "mood": story.get("mood", "mystery"),
        "title": story.get("title", "Untitled"),
        "lines": lines,
    }


def _caption_segments(plan: dict) -> list[dict]:
    segments = []
    for shot in plan["shots"]:
        words = []
        for w in shot.get("words", []):
            words.append({
                "text": w["text"],
                "start": shot["line_start"] + w["start"] / 1000.0,
                "end": shot["line_start"] + w["end"] / 1000.0,
            })
        segments.append({
            "start": shot["line_start"],
            "end": shot["line_start"] + shot["speech"],
            "words": words,
        })
    return segments


# ---------------------------------------------------------------------------
# Step 2: audio mix
# ---------------------------------------------------------------------------

def build_audio(plan: dict, story: dict, workdir: Path, progress=None,
                start: float = 0.27, end: float = 0.36) -> dict:
    """Mix narration and score. Writes mix.wav plus isolated stems."""
    _report(progress, start, "Adding audio & music · composing the score")
    total = float(plan["total"])
    shots = plan["shots"]
    workdir.mkdir(parents=True, exist_ok=True)
    stems = workdir / "stems"
    stems.mkdir(parents=True, exist_ok=True)

    voice = np.zeros(int(total * SR) + SR, dtype=np.float32)
    starts = [float(s["line_start"]) for s in shots]
    for n, shot in enumerate(shots):
        if not shot.get("mp3"):
            continue
        pcm = _decode(Path(shot["mp3"]))
        if pcm.size == 0:
            continue
        at = int(shot["line_start"] * SR)
        # Belt and braces: even if a plan ever carried a too-short slot, one
        # line can never bleed into the next speaker's line.
        later = [t for t in starts if t > float(shot["line_start"]) + 0.05]
        limit = min(voice.size, int(min(later) * SR) - int(0.05 * SR)) if later else voice.size
        stop = min(limit, at + pcm.size)
        if stop <= at:
            continue
        voice[at:stop] += pcm[: stop - at]
    vpeak = float(np.max(np.abs(voice))) or 1.0
    voice = voice / vpeak * 0.86
    _report(progress, start + (end - start) * 0.35, "Adding audio & music · mixing the voiceover")

    cuts = [s["start"] for s in shots[1:]]
    twist_at = shots[6]["start"] if len(shots) > 6 else (shots[-1]["start"] if shots else 0)
    music_path = workdir / "score.wav"
    music.build_score(total, story.get("mood", "mystery"), cuts, twist_at, music_path)
    bed = _decode(music_path)
    if bed.size < voice.size:
        bed = np.pad(bed, (0, voice.size - bed.size))
    else:
        bed = bed[: voice.size]
    _report(progress, start + (end - start) * 0.65, "Adding audio & music · ducking the score")

    env = _smooth(np.abs(voice), int(SR * 0.12))
    duck = 1.0 - 0.62 * np.clip(env / 0.22, 0, 1)
    bed = bed * 0.30 * duck

    # Stems are the final-level contributions; the mix adds glue compression
    # and fades on top. Keeping them separate lets the web editor mute or
    # rebalance narration and music independently.
    voice_stem = voice * 0.92
    bed_stem = bed
    mix = np.tanh((voice_stem + bed_stem) * 1.05) * 0.92
    fade = int(0.25 * SR)
    mix[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
    out_fade = int(1.1 * SR)
    mix[-out_fade:] *= np.linspace(1, 0, out_fade, dtype=np.float32)

    audio_path = workdir / "mix.wav"
    _write_wav(audio_path, np.stack([mix, mix], axis=1))
    voice_path = stems / "voice.wav"
    music_out = stems / "music.wav"
    _write_wav(voice_path, np.stack([voice_stem, voice_stem], axis=1))
    _write_wav(music_out, np.stack([bed_stem, bed_stem], axis=1))
    _report(progress, end, "Mixing the soundtrack")
    return {"mix": audio_path, "voice": voice_path, "music": music_out}


# ---------------------------------------------------------------------------
# Step 3: final assembly (shared by plate renders and Studio captures)
# ---------------------------------------------------------------------------

def _assemble(plan: dict, story: dict, code: str, workdir: Path, outdir: Path, video_join: Path,
              audio_paths: dict, watermark: bool, fast: bool, progress, ranges: dict) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    total = float(plan["total"])
    shots = plan["shots"]

    # ---- captions ----------------------------------------------------------
    _report(progress, ranges["captions"], "Adding subtitles")
    segments = _caption_segments(plan)
    chunks = caption_chunks(segments)
    ass_path = workdir / "captions.ass"
    build_captions(segments, ass_path)
    fontdir = workdir / "fonts"
    fontdir.mkdir(exist_ok=True)
    for f in FONTS.glob("*.ttf"):
        shutil.copy2(f, fontdir / f.name)

    # ---- clean master (no captions, no watermark) --------------------------
    vf = [
        "vignette=PI/5",
        "eq=contrast=1.04:saturation=1.05",
        "fade=t=in:st=0:d=0.3",
        f"fade=t=out:st={max(0, total - 0.7):.2f}:d=0.7",
    ]
    if not fast:
        vf.insert(1, "noise=alls=5:allf=t+u")
    preset = "ultrafast" if fast else "veryfast"
    crf = "24" if fast else "20"
    clean_path = outdir / "clean.mp4"
    _report(progress, ranges["clean"][0], "Rendering the final cut · picture lock")
    c0, c1 = ranges["clean"]

    def clean_cb(frac: float):
        _report(progress, c0 + (c1 - c0) * frac, "Rendering the final cut · encoding picture")

    cmd = [
        FFMPEG, "-y", "-v", "error", "-i", str(video_join), "-i", str(audio_paths["mix"]),
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-t", f"{total:.3f}", str(clean_path),
    ]
    _run_progress(cmd, total, clean_cb, timeout=900)
    _report(progress, c1, "Rendering the final cut · picture lock")

    # ---- final MP4: captions (and optional watermark) burned in ------------
    wm_path = None
    if watermark:
        wm_path = workdir / "wm.png"
        scenes.watermark_image().save(wm_path)
    out_path = outdir / "final.mp4"
    ass_filter = "ass=captions.ass:fontsdir=fonts"
    f0, f1 = ranges["final"]
    _report(progress, f0, "Rendering the final cut · burning in subtitles")

    def final_cb(frac: float):
        _report(progress, f0 + (f1 - f0) * frac, "Rendering the final cut · burning in subtitles")

    if wm_path:
        cmd = [
            FFMPEG, "-y", "-v", "error", "-i", str(clean_path), "-loop", "1", "-i", str(wm_path),
            "-filter_complex",
            f"[1:v]scale={int(WIDTH*0.30)}:-1[wm];"
            f"[0:v][wm]overlay={int(WIDTH*0.045)}:{int(HEIGHT*0.88)}:format=auto[withwm];"
            f"[withwm]{ass_filter}[v]",
            "-map", "[v]", "-map", "0:a",
            "-c:v", "libx264", "-preset", preset, "-crf", "21" if not fast else "24",
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
            "-t", f"{total:.3f}", str(out_path),
        ]
    else:
        cmd = [
            FFMPEG, "-y", "-v", "error", "-i", str(clean_path),
            "-vf", ass_filter,
            "-c:v", "libx264", "-preset", preset, "-crf", "21" if not fast else "24",
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
            "-t", f"{total:.3f}", str(out_path),
        ]
    _run_progress(cmd, total, final_cb, timeout=900, cwd=str(workdir))
    _report(progress, f1, "Rendering the final cut · subtitles burned in")
    _report(progress, ranges["pack"], "Packing your download")

    # ---- stems, captions, editor project, poster, metadata ----------------
    stems_dir = outdir / "stems"
    stems_dir.mkdir(exist_ok=True)
    for key in ("voice", "music"):
        src = audio_paths.get(key)
        if src and Path(src).exists():
            shutil.copy2(src, stems_dir / f"{key}.wav")

    (outdir / "captions.json").write_text(json.dumps(chunks, indent=1), encoding="utf-8")
    timeline = {
        "code": code,
        "title": story.get("title", "Untitled"),
        "voice": plan.get("voice"),
        "mood": story.get("mood"),
        "duration": round(total, 3),
        "intro": INTRO,
        "outro": OUTRO,
        "bodyDuration": round(float(plan["body_duration"]), 3),
        "shots": [
            {
                "index": s["index"], "start": s["start"], "duration": s["duration"],
                "lineStart": s["line_start"], "speech": s["speech"],
                "text": (plan["lines"][s["index"]].get("text") if s["index"] < len(plan["lines"]) else ""),
                "kind": (plan["lines"][s["index"]].get("kind") if s["index"] < len(plan["lines"]) else ""),
                "shot": (plan["lines"][s["index"]].get("shot") if s["index"] < len(plan["lines"]) else {}),
            }
            for s in shots
        ],
        "cast": story.get("cast", []),
    }
    (outdir / "timeline.json").write_text(json.dumps(timeline, indent=1), encoding="utf-8")

    poster = scenes.poster(story, code)
    poster_path = outdir / "poster.jpg"
    poster.save(poster_path, quality=88)

    meta = {
        "code": code,
        "duration": round(total, 2),
        "width": WIDTH,
        "height": HEIGHT,
        "fps": FPS,
        "watermark": bool(watermark),
        "voice": plan.get("voice"),
        "size": out_path.stat().st_size,
        "shots": len(shots),
        "captions": len(chunks),
        "title": story["title"],
        "mood": story.get("mood"),
        "clean": True,
        "stems": True,
    }
    editor.init_project(code, story.get("title", "Untitled"), round(total, 3), chunks, has_stems=True,
                        shots=shots, intro=INTRO, outro=OUTRO)
    (outdir / "story.json").write_text(json.dumps(story, indent=2), encoding="utf-8")
    (outdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


# ---------------------------------------------------------------------------
# Standard render (illustrated plates generated on the server)
# ---------------------------------------------------------------------------

def render(story: dict, voice_id: str, code: str, watermark: bool = False,
           progress=None, fast: bool = False) -> dict:
    """Render a finished vertical MP4. Returns metadata."""
    t0 = time.time()
    outdir = VIDEOS / code
    framedir = FRAMES / code
    outdir.mkdir(parents=True, exist_ok=True)
    if framedir.exists():
        shutil.rmtree(framedir, ignore_errors=True)
    framedir.mkdir(parents=True, exist_ok=True)

    _report(progress, 0.03, "Reading your script")
    plan = prepare(story, voice_id, progress, ranges={"angles": 0.06, "voice_start": 0.10, "voice_end": 0.26})
    shots = plan["shots"]
    seed = plan["seed"]
    total = float(plan["total"])

    audio_paths = build_audio(plan, story, framedir, progress, start=0.27, end=0.36)

    # ---- art ---------------------------------------------------------------
    _report(progress, 0.36, "Building the scenes")
    plates = []
    for i, shot in enumerate(shots):
        idx = shot["index"]
        plate = _composite_shot(story, shots[i]["line"] if "line" in shots[i] else plan["lines"][idx],
                                idx, seed, framedir / f"shot{idx:02d}.png")
        plates.append(plate)
        _report(progress, 0.36 + 0.12 * (i + 1) / len(shots),
                f"Building the scenes · shot {i + 1} of {len(shots)}")

    intro_img = framedir / "intro.png"
    outro_img = framedir / "outro.png"
    scenes.title_card(story["title"], story.get("mood", "mystery"), seed).save(intro_img)
    scenes.outro_card(code, "subanimations.com/get", story.get("mood", "mystery")).save(outro_img)
    _report(progress, 0.48, "Filming shot by shot · opening title")

    # ---- clips -------------------------------------------------------------
    clips = [_clip_from_image(intro_img, INTRO, framedir / "c_intro.mp4", 0, 0.06, fast)]
    _report(progress, 0.50, "Filming shot 1 of %d" % len(shots))
    for i, shot in enumerate(shots):
        direction = 1 if i % 2 == 0 else -1
        line = plan["lines"][shot["index"]]
        zoom = 0.14 if line.get("shot", {}).get("shot") == "close" else 0.10
        clips.append(_clip_from_image(plates[i], shot["duration"], framedir / f"c_{i:02d}.mp4",
                                      direction, zoom, fast))
        _report(progress, 0.50 + 0.27 * (i + 1) / len(shots),
                f"Filming shot {i + 1} of {len(shots)}")
    clips.append(_clip_from_image(outro_img, OUTRO, framedir / "c_outro.mp4", 0, 0.05, fast))

    video_join = framedir / "join.mp4"
    _concat(clips, video_join)
    _report(progress, 0.79, "Cutting it together")

    meta = _assemble(
        plan, story, code, framedir, outdir, video_join, audio_paths, watermark, fast, progress,
        ranges={"captions": 0.81, "clean": (0.84, 0.905), "final": (0.905, 0.975), "pack": 0.98},
    )
    meta["renderSeconds"] = round(time.time() - t0, 1)
    (outdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.rmtree(framedir, ignore_errors=True)
    _report(progress, 1.0, "Ready")
    return meta


# ---------------------------------------------------------------------------
# Studio capture render (frames recorded inside Roblox Studio)
# ---------------------------------------------------------------------------

def render_from_frames(story: dict, plan: dict, voice_id: str, code: str, fps: float,
                       frames_dir: Path, frame_ext: str, frames_received: int,
                       watermark: bool = False, progress=None, fast: bool = False) -> dict:
    """Stitch Studio viewport frames with narration, score and captions."""
    t0 = time.time()
    outdir = VIDEOS / code
    framedir = FRAMES / code
    outdir.mkdir(parents=True, exist_ok=True)
    if framedir.exists():
        shutil.rmtree(framedir, ignore_errors=True)
    framedir.mkdir(parents=True, exist_ok=True)
    shots = plan["shots"]
    seed = plan["seed"]
    body = float(plan["body_duration"])
    total = float(plan["total"])
    mood = story.get("mood", "mystery")

    _report(progress, 0.52, "Mixing audio & narration")
    audio_paths = build_audio(plan, story, framedir, progress, start=0.52, end=0.60)

    # ---- Studio footage ----------------------------------------------------
    _report(progress, 0.60, "Framing Studio footage")
    pattern = frames_dir / f"frame_%05d.{frame_ext}"
    body_path = framedir / "studio_body.mp4"
    vf = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={WIDTH}:{HEIGHT},fps={FPS},format=yuv420p"
    )
    # If Studio captured fewer frames than expected (slow machine, dropped
    # captures), hold the last frame so the picture still covers the voiceover.
    recorded = float(frames_received) / max(0.1, float(fps))
    pad = max(1.0, body - recorded + 0.6)
    cmd = [
        FFMPEG, "-y", "-v", "error", "-framerate", str(fps), "-i", str(pattern),
        "-vf", vf + f",tpad=stop_mode=clone:stop_duration={pad:.2f}",
        "-t", f"{body:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "ultrafast" if fast else "veryfast",
        "-crf", "21" if fast else "18", "-pix_fmt", "yuv420p", "-an", str(body_path),
    ]
    res = _run(cmd, timeout=600)
    if res.returncode != 0:
        raise RuntimeError(f"Studio footage encode failed: {res.stderr[-500:]}")
    _report(progress, 0.68, "Framing Studio footage · upscaling to 1080 × 1920")

    intro_img = framedir / "intro.png"
    outro_img = framedir / "outro.png"
    scenes.title_card(story["title"], mood, seed).save(intro_img)
    scenes.outro_card(code, "subanimations.com/get", mood).save(outro_img)
    intro_clip = _clip_from_image(intro_img, INTRO, framedir / "c_intro.mp4", 0, 0.06, fast)
    outro_clip = _clip_from_image(outro_img, OUTRO, framedir / "c_outro.mp4", 0, 0.05, fast)
    _report(progress, 0.71, "Cutting the Studio shots together")
    video_join = framedir / "join.mp4"
    _concat([intro_clip, body_path, outro_clip], video_join)
    _report(progress, 0.73, "Locking the Studio footage")

    meta = _assemble(
        plan, story, code, framedir, outdir, video_join, audio_paths, watermark, fast, progress,
        ranges={"captions": 0.75, "clean": (0.77, 0.88), "final": (0.88, 0.97), "pack": 0.98},
    )
    meta["renderSeconds"] = round(time.time() - t0, 1)
    meta["studioFrames"] = int(frames_received)
    meta["source"] = "roblox-studio"
    (outdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.rmtree(framedir, ignore_errors=True)
    try:
        shutil.rmtree(frames_dir, ignore_errors=True)
    except Exception:
        pass
    _report(progress, 1.0, "Ready")
    return meta


def probe(path: Path) -> dict:
    from .config import FFPROBE
    res = _run([FFPROBE, "-v", "error", "-print_format", "json",
                "-show_format", "-show_streams", str(path)], timeout=60)
    try:
        return json.loads(res.stdout)
    except Exception:
        return {}

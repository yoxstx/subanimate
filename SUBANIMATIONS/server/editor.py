"""Video editor backend: projects, audio uploads and MP4 export.

Every finished render now also writes a *clean master* (``clean.mp4`` with no
burned captions), separate narration/music stems and an ``edit.json`` project.
The editor in the browser edits that project (subtitles, audio tracks, trim /
split clips) and asks the server to export it to a new MP4.

Older videos that only have ``final.mp4`` still open in the editor through a
lazily built fallback project, so nothing that already exists breaks.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont

from .config import FFMPEG, FFPROBE, FONTS, FPS, HEIGHT, VIDEOS, WIDTH

SR = 44100
CUTTABLE = ("voice", "music", "mix", "original")
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"}
COLORS = {"white": "FFFFFF", "yellow": "FFD23F", "orange": "FF8A1E", "pink": "FF6FA8", "mint": "7CE7A4"}
SIZES = {"sm": 62, "md": 82, "lg": 102}
MAX_FILE_BYTES = 40 * 1024 * 1024


# ---------------------------------------------------------------------------
# Paths + project basics
# ---------------------------------------------------------------------------

def vdir(code: str) -> Path:
    return VIDEOS / str(code).upper()


def project_path(code: str) -> Path:
    return vdir(code) / "edit.json"


def has_clean(code: str) -> bool:
    return (vdir(code) / "clean.mp4").exists()


def master_path(code: str) -> Path | None:
    """The caption-free master if one exists, otherwise the final MP4."""
    folder = vdir(code)
    clean = folder / "clean.mp4"
    if clean.exists():
        return clean
    final = folder / "final.mp4"
    return final if final.exists() else None


def _probe_duration(path: Path) -> float:
    try:
        res = subprocess.run(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of",
             "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return round(float(res.stdout.strip()), 3)
    except Exception:
        return 0.0


def _safe_upload_name(name: str) -> str:
    stem = Path(name or "audio").stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.")[:48] or "audio"
    return f"{stem}.wav"


# ---------------------------------------------------------------------------
# Project creation / loading
# ---------------------------------------------------------------------------

def _clip(cid, start, end, label, kind):
    return {"id": cid, "start": round(float(start), 3), "end": round(float(end), 3),
            "label": label, "kind": kind}


def _cap(cid, start, end, text):
    return {"id": cid, "start": round(float(start), 3), "end": round(float(end), 3), "text": str(text)}


def _tracks_for(code: str, duration: float) -> list[dict]:
    folder = vdir(code)
    tracks: list[dict] = []
    if (folder / "stems" / "voice.wav").exists() and (folder / "stems" / "music.wav").exists():
        tracks.append({"id": "voice", "kind": "voice", "name": "Voiceover", "duration": round(duration, 3),
                       "volume": 1.0, "muted": False, "start": 0.0, "custom": False})
        tracks.append({"id": "music", "kind": "music", "name": "Music & score", "duration": round(duration, 3),
                       "volume": 1.0, "muted": False, "start": 0.0, "custom": False})
    elif (folder / "stems" / "mix.wav").exists():
        tracks.append({"id": "mix", "kind": "mix", "name": "Mixed audio", "duration": round(duration, 3),
                       "volume": 1.0, "muted": False, "start": 0.0, "custom": False})
    else:
        tracks.append({"id": "original", "kind": "original", "name": "Original audio", "duration": round(duration, 3),
                       "volume": 1.0, "muted": False, "start": 0.0, "custom": False})
    return tracks


def _track_src(code: str, kind: str) -> str:
    c = str(code).upper()
    if kind == "voice":
        return f"/media/videos/{c}/stems/voice.wav"
    if kind == "music":
        return f"/media/videos/{c}/stems/music.wav"
    if kind == "mix":
        return f"/media/videos/{c}/stems/mix.wav"
    return f"/media/videos/{c}/clean.mp4"


def public_track(code: str, track: dict) -> dict:
    out = dict(track)
    c = str(code).upper()
    if out.get("custom"):
        out["src"] = f"/media/videos/{c}/audio/{out['file']}"
    elif out.get("kind") == "original" and not (vdir(c) / "clean.mp4").exists():
        # Legacy videos only have final.mp4; the original track lives inside it.
        out["src"] = f"/media/videos/{c}.mp4"
    else:
        out["src"] = _track_src(c, out.get("kind", "original"))
    return out


def init_project(code: str, title: str, duration: float, chunks: list[dict] | None = None, *,
                 has_stems: bool = True, shots: list[dict] | None = None, intro: float = 1.5,
                 outro: float = 2.3, clips: list[dict] | None = None, audio: list[dict] | None = None,
                 burned: bool = False, fps: int = FPS, size: tuple[int, int] = (WIDTH, HEIGHT)) -> dict:
    """Write ``edit.json`` for a freshly rendered (or edited) video."""
    folder = vdir(code)
    folder.mkdir(parents=True, exist_ok=True)
    duration = round(float(duration or 0), 3)

    if clips is None:
        clips = []
        if shots:
            if intro > 0.05:
                clips.append(_clip("c0", 0.0, min(intro, duration), "Opening title", "intro"))
            for i, shot in enumerate(shots):
                s = float(shot.get("start", 0))
                e = min(duration, s + float(shot.get("duration", 0)))
                if e - s > 0.05:
                    label = f"Shot {i + 1}"
                    kind = "shot"
                    clips.append(_clip(f"s{i + 1}", s, e, label, kind))
            last = clips[-1]["end"] if clips else 0.0
            if duration - last > 0.05:
                clips.append(_clip("cout", last, duration, "End card", "outro"))
        if not clips:
            clips.append(_clip("c0", 0.0, max(0.1, duration), "Full video", "full"))

    if audio is None:
        audio = _tracks_for(code, duration)

    caps = []
    for i, chunk in enumerate(chunks or []):
        text = str(chunk.get("text") or "").strip()
        if not text:
            continue
        start = max(0.0, float(chunk.get("start") or 0))
        end = max(start + 0.15, float(chunk.get("end") or (start + 1.0)))
        if start >= duration:
            continue
        caps.append(_cap(f"k{i + 1}", start, min(end, duration), text))

    project = {
        "version": 1,
        "code": str(code).upper(),
        "title": title or "Untitled",
        "duration": duration,
        "fps": int(fps or FPS),
        "size": [int(size[0]), int(size[1])],
        "burnedCaptions": bool(burned),
        "clips": clips,
        "audio": audio,
        "captions": caps,
        "subtitleStyle": {"size": "md", "color": "white", "enabled": True},
    }
    save_project(code, project)
    return project


def _fallback_captions_from_story(story: dict, duration: float, intro: float, outro: float) -> list[dict]:
    """Rough caption timings for legacy videos without captions.json."""
    lines = story.get("lines") or []
    if not lines:
        return []
    body = max(1.0, duration - intro - outro)
    weights = [max(4, len(str(line.get("text") or ""))) for line in lines]
    total_w = float(sum(weights)) or 1.0
    caps: list[dict] = []
    cursor = intro
    for line, weight in zip(lines, weights):
        span = body * weight / total_w
        text = str(line.get("text") or "").strip()
        if not text:
            cursor += span
            continue
        words = text.split()
        groups, cur = [], []
        for w in words:
            cur.append(w)
            if len(cur) >= 4 or len(" ".join(cur)) >= 20:
                groups.append(cur)
                cur = []
        if cur:
            groups.append(cur)
        weights_g = [max(2, len(" ".join(g))) for g in groups]
        tw = float(sum(weights_g)) or 1.0
        c = cursor
        for g, wg in zip(groups, weights_g):
            gs = span * wg / tw
            caps.append({"start": round(c, 3), "end": round(c + gs * 0.94, 3), "text": " ".join(g).upper()})
            c += gs
        cursor += span
    return caps


def ensure_project(code: str) -> dict | None:
    """Return the saved project; build a fallback one for legacy videos."""
    code = str(code).upper()
    folder = vdir(code)
    if not folder.exists():
        return None
    saved = load_project(code)
    if saved:
        master = master_path(code)
        saved["hasClean"] = has_clean(code)
        saved["hasStems"] = (folder / "stems" / "voice.wav").exists() or (folder / "stems" / "mix.wav").exists()
        # An edit exported from a legacy master keeps the old captions in its
        # clean.mp4 copy, so remember that flag instead of trusting the file alone.
        saved["burnedCaptions"] = bool(saved.get("burnedCaptions")) or not saved["hasClean"]
        if master and not saved.get("duration"):
            saved["duration"] = _probe_duration(master)
        return saved

    meta = {}
    if (folder / "meta.json").exists():
        try:
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    story = {}
    if (folder / "story.json").exists():
        try:
            story = json.loads((folder / "story.json").read_text(encoding="utf-8"))
        except Exception:
            story = {}
    timeline = {}
    if (folder / "timeline.json").exists():
        try:
            timeline = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
        except Exception:
            timeline = {}
    chunks = None
    if (folder / "captions.json").exists():
        try:
            chunks = json.loads((folder / "captions.json").read_text(encoding="utf-8"))
        except Exception:
            chunks = None

    master = master_path(code)
    duration = float(meta.get("duration") or timeline.get("duration") or 0)
    if not duration and master:
        duration = _probe_duration(master)
    duration = max(0.1, round(duration, 3))
    intro = float(timeline.get("intro") or 1.5)
    outro = float(timeline.get("outro") or 2.3)

    clips = None
    shots = timeline.get("shots")
    if isinstance(shots, list) and shots:
        clips = []
        if intro > 0.05:
            clips.append(_clip("c0", 0.0, min(intro, duration), "Opening title", "intro"))
        for i, shot in enumerate(shots):
            s = float(shot.get("start") or 0)
            d = float(shot.get("duration") or 0)
            e = min(duration, s + d)
            if e - s > 0.05:
                clips.append(_clip(f"s{i + 1}", s, e, f"Shot {i + 1}", "shot"))
        last = clips[-1]["end"] if clips else 0.0
        if duration - last > 0.05:
            clips.append(_clip("cout", last, duration, "End card", "outro"))

    if chunks is None:
        base = _fallback_captions_from_story(story, duration, intro, outro) if story else []
        chunks = [{"start": c["start"], "end": c["end"], "text": c["text"]} for c in base]

    title = meta.get("title") or story.get("title") or "Untitled"
    project = init_project(
        code, title, duration, chunks,
        has_stems=True, shots=None, clips=clips, audio=None,
        burned=not has_clean(code),
        fps=int(meta.get("fps") or FPS),
        size=(int(meta.get("width") or WIDTH), int(meta.get("height") or HEIGHT)),
    )
    return project


def load_project(code: str) -> dict | None:
    path = project_path(code)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) and data.get("clips") is not None else None


def save_project(code: str, project: dict) -> None:
    path = project_path(code)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(project, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------------------
# Sanitising editor changes coming from the browser
# ---------------------------------------------------------------------------

def _num(value, default=0.0, lo=-1e6, hi=1e6) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(out):
        return default
    return max(lo, min(hi, out))


def sanitize_project(code: str, data: dict) -> dict:
    """Validate an edited project before it is saved or exported."""
    code = str(code).upper()
    folder = vdir(code)
    base = ensure_project(code) or {}
    master_dur = float(base.get("duration") or 1.0)
    master = master_path(code)
    if master:
        master_dur = max(master_dur, 0.0)

    # --- clips: ordered ranges of the master timeline ----------------------
    raw_clips = data.get("clips")
    clips: list[dict] = []
    if isinstance(raw_clips, list):
        for i, raw in enumerate(raw_clips[:120]):
            if not isinstance(raw, dict):
                continue
            s = round(_num(raw.get("start"), 0.0, 0.0, master_dur), 3)
            e = round(_num(raw.get("end"), 0.0, 0.0, master_dur), 3)
            if e - s < 0.08:
                continue
            label = str(raw.get("label") or f"Clip {len(clips) + 1}")[:40]
            kind = str(raw.get("kind") or "shot")[:12]
            cid = re.sub(r"[^A-Za-z0-9_-]", "", str(raw.get("id") or ""))[:24] or f"c{i + 1}"
            if any(c["id"] == cid for c in clips):
                cid = f"{cid}-{len(clips) + 1}"
            clips.append(_clip(cid, s, e, label, kind))
    if not clips:
        clips = base.get("clips") or [_clip("c0", 0.0, master_dur, "Full video", "full")]
    total = round(sum(c["end"] - c["start"] for c in clips), 3)

    # --- audio: cuttable stems + uploaded custom tracks --------------------
    raw_audio = data.get("audio")
    audio: list[dict] = []
    allowed_cuttable = {t["kind"] for t in _tracks_for(code, master_dur)}
    seen_kinds: set[str] = set()
    audio_dir = folder / "audio"
    if isinstance(raw_audio, list):
        for raw in raw_audio[:14]:
            if not isinstance(raw, dict):
                continue
            kind = str(raw.get("kind") or "")
            muted = bool(raw.get("muted"))
            volume = round(_num(raw.get("volume"), 1.0, 0.0, 2.0), 2)
            if kind in CUTTABLE:
                if kind not in allowed_cuttable or kind in seen_kinds:
                    continue
                seen_kinds.add(kind)
                names = {"voice": "Voiceover", "music": "Music & score", "mix": "Mixed audio",
                         "original": "Original audio"}
                audio.append({"id": kind, "kind": kind, "name": names[kind],
                              "duration": round(master_dur, 3), "volume": volume, "muted": muted,
                              "start": 0.0, "custom": False})
            elif kind == "custom":
                fname = Path(str(raw.get("file") or "")).name
                if not fname or fname != str(raw.get("file") or "") or fname.startswith("."):
                    continue
                if not (audio_dir / fname).exists():
                    continue
                dur = round(_num(raw.get("duration"), 0.0, 0.0, 3600.0), 3)
                audio.append({"id": re.sub(r"[^A-Za-z0-9_-]", "", str(raw.get("id") or ""))[:24] or f"u{len(audio)}",
                              "kind": "custom", "name": str(raw.get("name") or fname)[:80],
                              "file": fname, "duration": dur, "volume": volume, "muted": muted,
                              "start": round(_num(raw.get("start"), 0.0, 0.0, max(0.0, total)), 3),
                              "custom": True})

    # --- captions -----------------------------------------------------------
    raw_caps = data.get("captions")
    captions: list[dict] = []
    if isinstance(raw_caps, list):
        for raw in raw_caps[:240]:
            if not isinstance(raw, dict):
                continue
            text = re.sub(r"[\r\n]+", " ", str(raw.get("text") or "")).strip()[:180]
            if not text:
                continue
            s = round(_num(raw.get("start"), 0.0, 0.0, max(0.1, total)), 3)
            e = round(_num(raw.get("end"), s + 1.0, 0.0, max(0.1, total) + 2.0), 3)
            if e - s < 0.12:
                e = round(s + 0.4, 3)
            cid = re.sub(r"[^A-Za-z0-9_-]", "", str(raw.get("id") or ""))[:24] or f"k{len(captions) + 1}"
            if any(c["id"] == cid for c in captions):
                cid = f"{cid}-{len(captions) + 1}"
            captions.append(_cap(cid, s, e, text))
    captions.sort(key=lambda c: c["start"])

    style_in = data.get("subtitleStyle") if isinstance(data.get("subtitleStyle"), dict) else {}
    style = {
        "size": style_in.get("size") if style_in.get("size") in SIZES else "md",
        "color": style_in.get("color") if style_in.get("color") in COLORS else "white",
        "enabled": bool(style_in.get("enabled", True)),
    }

    project = {
        "version": 1,
        "code": code,
        "title": re.sub(r"\s+", " ", str(data.get("title") or base.get("title") or "Untitled")).strip()[:90] or "Untitled",
        "duration": round(master_dur, 3),
        "fps": int(base.get("fps") or FPS),
        "size": base.get("size") or [WIDTH, HEIGHT],
        "burnedCaptions": bool(base.get("burnedCaptions")),
        "clips": clips,
        "audio": audio,
        "captions": captions,
        "subtitleStyle": style,
    }
    return project


def timeline_duration(project: dict) -> float:
    return round(sum(max(0.0, float(c["end"]) - float(c["start"])) for c in project.get("clips", [])), 3)


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def _run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, cwd=None, timeout=timeout)


def _decode(path: Path, sr: int = SR) -> np.ndarray:
    """Decode any audio/video file's audio to stereo float32 at ``sr``."""
    res = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"],
        capture_output=True, timeout=300,
    )
    if res.returncode != 0:
        return np.zeros((0, 2), dtype=np.float32)
    arr = np.frombuffer(res.stdout, dtype=np.float32)
    if arr.size % 2:
        arr = arr[:-1]
    return arr.reshape(-1, 2).copy()


def _write_wav(path: Path, stereo: np.ndarray, sr: int = SR) -> None:
    stereo = np.asarray(stereo, dtype=np.float32)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=1)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
    if peak > 0.98:
        stereo = stereo * (0.97 / peak)
    data = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(data.tobytes())


def _cut_audio(arr: np.ndarray, clips: list[dict], total: float, sr: int = SR) -> np.ndarray:
    out = np.zeros((int(round(total * sr)) + 1, 2), dtype=np.float32)
    pos = 0
    for clip in clips:
        a = int(round(float(clip["start"]) * sr))
        b = int(round(float(clip["end"]) * sr))
        if b <= a:
            continue
        seg = arr[a:b]
        if seg.shape[0] < b - a:
            seg = np.pad(seg, ((0, (b - a) - seg.shape[0]), (0, 0)))
        stop = min(out.shape[0], pos + seg.shape[0])
        out[pos:stop] += seg[: stop - pos]
        pos += seg.shape[0]
    return out


def mix_audio(code: str, project: dict, total: float, out_wav: Path, sr: int = SR) -> dict:
    """Mix all kept audio tracks into one WAV following the clip list."""
    folder = vdir(code)
    clips = project.get("clips") or []
    mix = np.zeros((int(round(total * sr)) + 1, 2), dtype=np.float32)
    used: list[str] = []
    for track in project.get("audio") or []:
        if track.get("muted"):
            continue
        vol = float(track.get("volume") or 0.0)
        if vol <= 0.001:
            continue
        kind = track.get("kind")
        if kind in CUTTABLE:
            if kind == "voice":
                src = folder / "stems" / "voice.wav"
            elif kind == "music":
                src = folder / "stems" / "music.wav"
            elif kind == "mix":
                src = folder / "stems" / "mix.wav"
            else:
                src = master_path(code)
            if not src or not Path(src).exists():
                continue
            arr = _decode(Path(src), sr)
            if arr.size == 0:
                continue
            arr = _cut_audio(arr, clips, total, sr)
            mix += arr * vol
            used.append(kind)
        elif kind == "custom":
            src = folder / "audio" / Path(str(track.get("file") or "")).name
            if not src.exists():
                continue
            arr = _decode(src, sr)
            if arr.size == 0:
                continue
            start = max(0.0, float(track.get("start") or 0.0))
            at = int(round(start * sr))
            if at >= mix.shape[0]:
                continue
            seg = arr[: mix.shape[0] - at] * vol
            mix[at: at + seg.shape[0]] += seg
            used.append(track.get("name") or "custom")
    _write_wav(out_wav, mix, sr)
    return {"tracks": used}


def _is_full_cover(clips: list[dict], master_dur: float) -> bool:
    if not clips:
        return False
    cursor = 0.0
    for clip in clips:
        if abs(float(clip["start"]) - cursor) > 0.04:
            return False
        cursor = float(clip["end"])
    return abs(cursor - master_dur) <= 0.08


def _cut_video(master: Path, clips: list[dict], total: float, out: Path, fast: bool, on_progress) -> Path:
    parts = []
    for i, clip in enumerate(clips):
        parts.append(
            f"[0:v]trim=start={float(clip['start']):.4f}:end={float(clip['end']):.4f},"
            f"setpts=PTS-STARTPTS[v{i}]"
        )
    graph = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(clips))) + \
        f"concat=n={len(clips)}:v=1:a=0[v]"
    cmd = [
        FFMPEG, "-y", "-v", "error", "-i", str(master), "-filter_complex", graph,
        "-map", "[v]", "-an", "-t", f"{total:.3f}",
        "-c:v", "libx264", "-preset", "ultrafast" if fast else "veryfast",
        "-crf", "22" if fast else "18", "-pix_fmt", "yuv420p", str(out),
    ]
    from .render import _run_progress
    try:
        _run_progress(cmd, total, on_progress, timeout=900)
    except Exception as exc:
        raise RuntimeError(f"Clip render failed: {exc}")
    return out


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


def build_caption_file(project: dict, path: Path, w: int = WIDTH, h: int = HEIGHT) -> int:
    style = project.get("subtitleStyle") or {}
    size = SIZES.get(style.get("size"), SIZES["md"])
    colour = COLORS.get(style.get("color"), "FFFFFF")
    # ASS colours are &HAABBGGRR
    bgr = colour[4:6] + colour[2:4] + colour[0:2]
    family = _font_family()
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{family},{size},&H00{bgr},&H0000D2FF,&H00101010,&H90000000,0,0,0,0,100,100,1,0,1,9,3,2,90,90,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    count = 0
    for cap in project.get("captions") or []:
        text = str(cap.get("text") or "").strip()
        if not text:
            continue
        start = float(cap.get("start") or 0.0)
        end = float(cap.get("end") or 0.0)
        if end - start < 0.08:
            continue
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
        if not lines:
            continue
        body = r"{\fad(90,70)}" + r"\N".join(_ass_escape(ln).upper() for ln in lines)
        events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Cap,,0,0,0,,{body}")
        count += 1
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return count


def export(code: str, new_code: str, project: dict, uid: int | None, job_id: str | None,
           progress=None, fast: bool = False) -> dict:
    """Render the edited project to ``data/videos/<new_code>/final.mp4``."""
    from .render import _run_progress, _report

    t0 = time.time()
    code = str(code).upper()
    new_code = str(new_code).upper()
    folder = vdir(code)
    outdir = vdir(new_code)
    work = outdir / "work"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    outdir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    master = master_path(code)
    if not master or not master.exists():
        raise RuntimeError("This video's master file is missing.")
    master_dur = float(project.get("duration") or _probe_duration(master))
    clips = project.get("clips") or []
    if not clips:
        raise RuntimeError("The timeline has no clips left.")
    total = timeline_duration(project)
    if total < 0.3:
        raise RuntimeError("The edited video is too short. Keep at least one clip.")
    if total > master_dur + 0.25:
        raise RuntimeError("The clip list is longer than the master video.")

    width = int(project["size"][0]) if project.get("size") else WIDTH
    height = int(project["size"][1]) if project.get("size") else HEIGHT
    size = (width, height)

    _report(progress, 0.02, "Preparing the edit")
    time.sleep(0.05)

    # ---- audio -------------------------------------------------------------
    _report(progress, 0.05, "Mixing the audio")
    wav = work / "mix.wav"
    mix_audio(code, project, total, wav)
    _report(progress, 0.22, "Audio mixed")

    # ---- picture: trim / split / join the kept clips -----------------------
    full = _is_full_cover(clips, master_dur) or (
        len(clips) == 1 and abs(float(clips[0]["start"])) < 0.03 and abs(float(clips[0]["end"]) - master_dur) < 0.12)
    if full:
        cut_path = master
        _report(progress, 0.48, "Clips ready")
    else:
        _report(progress, 0.24, f"Cutting clips · {len(clips)} clip" + ("s" if len(clips) != 1 else ""))

        def cut_cb(frac: float):
            _report(progress, 0.24 + 0.24 * frac, f"Cutting clips · clip {max(1, min(len(clips), int(frac * len(clips)) + 1))} of {len(clips)}")

        cut_path = work / "cut.mp4"
        _cut_video(master, clips, total, cut_path, fast, cut_cb)
        _report(progress, 0.48, "Clips ready")

    # ---- captions ----------------------------------------------------------
    style = project.get("subtitleStyle") or {}
    use_caps = bool(style.get("enabled", True))
    ass_path = work / "captions.ass"
    cap_count = build_caption_file(project, ass_path, width, height) if use_caps else 0
    _report(progress, 0.52, "Adding subtitles" if cap_count else "Skipping subtitles (none kept)")

    fontdir = work / "fonts"
    fontdir.mkdir(exist_ok=True)
    if cap_count:
        for f in FONTS.glob("*.ttf"):
            shutil.copy2(f, fontdir / f.name)

    # ---- final encode ------------------------------------------------------
    out_path = outdir / "final.mp4"
    preset = "ultrafast" if fast else "veryfast"
    _report(progress, 0.56, "Rendering the final cut")

    def enc_cb(frac: float):
        _report(progress, 0.56 + 0.38 * frac, "Rendering the final cut")

    if cap_count:
        vf = "ass=captions.ass:fontsdir=fonts"
        cmd = [
            FFMPEG, "-y", "-v", "error", "-i", str(cut_path), "-i", str(wav),
            "-map", "0:v:0", "-map", "1:a:0", "-vf", vf,
            "-c:v", "libx264", "-preset", preset, "-crf", "22" if fast else "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-t", f"{total:.3f}", str(out_path),
        ]
        cwd = str(work)
    else:
        cmd = [
            FFMPEG, "-y", "-v", "error", "-i", str(cut_path), "-i", str(wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", preset, "-crf", "22" if fast else "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-t", f"{total:.3f}", str(out_path),
        ]
        cwd = None
    _run_progress(cmd, total, enc_cb, timeout=1200, cwd=cwd)
    _report(progress, 0.95, "Packing your download")

    # ---- clean master + stems + editor project for the exported video ------
    if full:
        shutil.copy2(master, outdir / "clean.mp4")
    else:
        shutil.copy2(cut_path, outdir / "clean.mp4")
    stems = outdir / "stems"
    stems.mkdir(exist_ok=True)
    shutil.copy2(wav, stems / "mix.wav")
    # clean master has no audio; keep the mixed track alongside it
    poster = outdir / "poster.jpg"
    src_poster = folder / "poster.jpg"
    if src_poster.exists():
        shutil.copy2(src_poster, poster)
    else:
        try:
            subprocess.run([FFMPEG, "-y", "-v", "error", "-ss", "0.5", "-i", str(out_path),
                            "-frames:v", "1", "-q:v", "3", str(poster)], capture_output=True, timeout=60)
        except Exception:
            pass
    for name in ("story.json",):
        src = folder / name
        if src.exists():
            shutil.copy2(src, outdir / name)

    caps = project.get("captions") or []
    exported = init_project(
        new_code, project.get("title") or "Untitled", total, caps, has_stems=True,
        clips=[_clip("c0", 0.0, total, "Full edited video", "full")],
        audio=[{"id": "mix", "kind": "mix", "name": "Mixed audio", "duration": round(total, 3),
                "volume": 1.0, "muted": False, "start": 0.0, "custom": False}],
        burned=not has_clean(code), size=size, fps=int(project.get("fps") or FPS),
    )
    exported["subtitleStyle"] = {"size": style.get("size", "md"), "color": style.get("color", "white"),
                                 "enabled": True}
    save_project(new_code, exported)

    meta = {
        "code": new_code,
        "duration": round(total, 2),
        "width": width,
        "height": height,
        "fps": int(project.get("fps") or FPS),
        "watermark": False,
        "voice": None,
        "size": out_path.stat().st_size,
        "shots": len(clips),
        "captions": cap_count,
        "title": project.get("title") or "Untitled",
        "mood": "edit",
        "clean": True,
        "stems": True,
        "source": "editor",
        "editOf": code,
        "renderSeconds": round(time.time() - t0, 1),
    }
    (outdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    _report(progress, 1.0, "Ready")
    return meta

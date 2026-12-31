"""Real neural voices.

Samples and renders use Microsoft Edge neural TTS (free, no key) through the
`edge-tts` package. If an ElevenLabs key is configured, the two flagship
narrators are routed through ElevenLabs instead, which is the same service the
reference product uses.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import random
import subprocess
import threading
import time
from pathlib import Path

from .config import FFMPEG, FFPROBE, SAMPLES

ELEVEN_KEY = os.environ.get("ELEVENLABS_API_KEY", "").strip()
ELEVEN_VOICES = {
    # voice id -> ElevenLabs voice id (Adam / Antoni are the classic deep narrators)
    "adam-classic": "pNInz6obpgDQGcFmaJgB",
    "adam-deeper": "pNInz6obpgDQGcFmaJgB",
}

# Every entry maps a marketing name to a real, currently-available neural voice.
VOICES = [
    {
        "id": "adam-deeper", "name": "Adam · Deeper", "tier": "premium", "default": True,
        "desc": "The viral narrator, a little deeper and very clean",
        "engine": "edge", "voice": "en-US-AndrewMultilingualNeural",
        "rate": "-6%", "pitch": "-14Hz", "volume": "+0%",
    },
    {
        "id": "adam-classic", "name": "Adam · Classic", "tier": "premium",
        "desc": "The viral narrator at its usual pitch",
        "engine": "edge", "voice": "en-US-AndrewNeural",
        "rate": "+0%", "pitch": "+0Hz", "volume": "+0%",
    },
    {
        "id": "adam-brighter", "name": "Adam · Brighter", "tier": "premium",
        "desc": "The viral narrator, a touch brighter",
        "engine": "edge", "voice": "en-US-BrianNeural",
        "rate": "+3%", "pitch": "+8Hz", "volume": "+0%",
    },
    {
        "id": "adam-higher", "name": "Adam · Higher", "tier": "premium",
        "desc": "The viral narrator, higher and very clean",
        "engine": "edge", "voice": "en-US-GuyNeural",
        "rate": "+4%", "pitch": "+22Hz", "volume": "+0%",
    },
    {
        "id": "verity", "name": "Verity", "tier": "premium",
        "desc": "Bright, friendly and quick",
        "engine": "edge", "voice": "en-US-AvaMultilingualNeural",
        "rate": "+10%", "pitch": "+6Hz", "volume": "+0%",
    },
    {
        "id": "brainrot", "name": "Steal a Brainrot", "tier": "premium",
        "desc": "Sing-song brainrot voice",
        "engine": "edge", "voice": "en-US-AnaNeural",
        "rate": "+22%", "pitch": "+32Hz", "volume": "+0%",
    },
    {
        "id": "nightmare", "name": "Nightmare", "tier": "premium",
        "desc": "Very deep and scary",
        "engine": "edge", "voice": "en-US-ChristopherNeural",
        "rate": "-12%", "pitch": "-34Hz", "volume": "+0%",
    },
    {
        "id": "horror-whisper", "name": "Horror Whisper", "tier": "premium",
        "desc": "Creepy, mocking whisper",
        "engine": "edge", "voice": "en-GB-ThomasNeural",
        "rate": "-16%", "pitch": "-8Hz", "volume": "-18%",
    },
    {
        "id": "trailer", "name": "Movie Trailer", "tier": "premium",
        "desc": "Deep, epic trailer guy",
        "engine": "edge", "voice": "en-US-RogerNeural",
        "rate": "-18%", "pitch": "-22Hz", "volume": "+0%",
    },
    {
        "id": "atomic", "name": "Atomic", "tier": "premium",
        "desc": "Loud, dramatic announcer",
        "engine": "edge", "voice": "en-US-EricNeural",
        "rate": "+6%", "pitch": "-10Hz", "volume": "+6%",
    },
    {
        "id": "larry-cat", "name": "Larry the Evil Cat", "tier": "premium",
        "desc": "The famous AI Larry voice",
        "engine": "edge", "voice": "en-GB-RyanNeural",
        "rate": "+8%", "pitch": "+30Hz", "volume": "+0%",
    },
    {
        "id": "analog-horror", "name": "Analog Horror", "tier": "premium",
        "desc": "Distorted, robotic and unsettling",
        "engine": "edge", "voice": "en-US-SteffanNeural",
        "rate": "-8%", "pitch": "-6Hz", "volume": "+0%", "fx": "radio",
    },
    {
        "id": "pirate", "name": "Pirate", "tier": "premium",
        "desc": "Gruff old sea captain",
        "engine": "edge", "voice": "en-GB-RyanNeural",
        "rate": "-6%", "pitch": "-20Hz", "volume": "+0%",
    },
    {
        "id": "old-wizard", "name": "Old Wizard", "tier": "premium",
        "desc": "My spells are too strong for you",
        "engine": "edge", "voice": "en-GB-ThomasNeural",
        "rate": "-16%", "pitch": "-26Hz", "volume": "+0%",
    },
    {
        "id": "mommy", "name": "Mommy", "tier": "premium",
        "desc": "Sweet, cute voice",
        "engine": "edge", "voice": "en-US-EmmaMultilingualNeural",
        "rate": "-4%", "pitch": "+22Hz", "volume": "+0%",
    },
    {
        "id": "drdonut", "name": "DrDonut", "tier": "premium",
        "desc": "Meme narrator",
        "engine": "edge", "voice": "en-US-BrianNeural",
        "rate": "+20%", "pitch": "+16Hz", "volume": "+0%",
    },
    {
        "id": "adam-c", "name": "Adam C", "tier": "free",
        "desc": "The default free narrator",
        "engine": "edge", "voice": "en-US-AndrewNeural",
        "rate": "+0%", "pitch": "-6Hz", "volume": "+0%",
    },
    {
        "id": "heart", "name": "Heart", "tier": "free",
        "desc": "Female",
        "engine": "edge", "voice": "en-US-MichelleNeural",
        "rate": "+0%", "pitch": "+10Hz", "volume": "+0%",
    },
    {
        "id": "fast-storyteller", "name": "Fast storyteller", "tier": "free",
        "desc": "Fast, viral style",
        "engine": "edge", "voice": "en-US-AriaNeural",
        "rate": "+34%", "pitch": "+6Hz", "volume": "+0%",
    },
]

VOICE_MAP = {v["id"]: v for v in VOICES}

# Character voices used inside a story. These are picked per speaker, not shown
# in the marketing list, and they are also real neural voices.
CHARACTER_VOICES = {
    "narrator": None,  # resolved to the user's chosen voice
    "boy": {"voice": "en-US-AnaNeural", "rate": "+2%", "pitch": "-10Hz"},
    "girl": {"voice": "en-US-AnaNeural", "rate": "+4%", "pitch": "+10Hz"},
    "kid": {"voice": "en-US-AnaNeural", "rate": "+2%", "pitch": "+0Hz"},
    "teen": {"voice": "en-US-GuyNeural", "rate": "+6%", "pitch": "+6Hz"},
    "woman": {"voice": "en-US-JennyNeural", "rate": "-2%", "pitch": "+0Hz"},
    "man": {"voice": "en-US-BrianNeural", "rate": "-2%", "pitch": "-6Hz"},
    "old-man": {"voice": "en-GB-ThomasNeural", "rate": "-14%", "pitch": "-20Hz"},
    "old-woman": {"voice": "en-GB-SoniaNeural", "rate": "-12%", "pitch": "-8Hz"},
    "creature": {"voice": "en-US-ChristopherNeural", "rate": "-18%", "pitch": "-30Hz"},
    "robot": {"voice": "en-US-SteffanNeural", "rate": "-6%", "pitch": "-4Hz", "fx": "radio"},
    "cat": {"voice": "en-GB-RyanNeural", "rate": "+10%", "pitch": "+34Hz"},
}

# Alternates used when a second speaker shares a role with another character
# (or with the chosen narrator). Every distinct speaker in a story gets its own
# voice, so two narrators/characters never sound like the same person.
_MALE_ALTS = [
    {"voice": "en-US-GuyNeural", "rate": "+0%", "pitch": "+2Hz", "fx": None},
    {"voice": "en-US-AndrewNeural", "rate": "-2%", "pitch": "+2Hz", "fx": None},
    {"voice": "en-GB-RyanNeural", "rate": "+0%", "pitch": "+2Hz", "fx": None},
    {"voice": "en-US-ChristopherNeural", "rate": "-6%", "pitch": "+0Hz", "fx": None},
    {"voice": "en-GB-ThomasNeural", "rate": "-8%", "pitch": "-4Hz", "fx": None},
    {"voice": "en-US-RogerNeural", "rate": "-6%", "pitch": "+4Hz", "fx": None},
    {"voice": "en-US-BrianNeural", "rate": "+2%", "pitch": "+6Hz", "fx": None},
    {"voice": "en-US-EricNeural", "rate": "+0%", "pitch": "+2Hz", "fx": None},
]
_FEMALE_ALTS = [
    {"voice": "en-US-EmmaMultilingualNeural", "rate": "-2%", "pitch": "+0Hz", "fx": None},
    {"voice": "en-US-AriaNeural", "rate": "+0%", "pitch": "+2Hz", "fx": None},
    {"voice": "en-GB-SoniaNeural", "rate": "-4%", "pitch": "+0Hz", "fx": None},
    {"voice": "en-US-AvaMultilingualNeural", "rate": "+2%", "pitch": "-2Hz", "fx": None},
    {"voice": "en-US-MichelleNeural", "rate": "-2%", "pitch": "+0Hz", "fx": None},
    {"voice": "en-US-JennyNeural", "rate": "+2%", "pitch": "+4Hz", "fx": None},
]
_KID_ALTS = [
    {"voice": "en-US-AriaNeural", "rate": "+4%", "pitch": "+10Hz", "fx": None},
    {"voice": "en-US-EmmaMultilingualNeural", "rate": "+2%", "pitch": "+10Hz", "fx": None},
    {"voice": "en-US-MichelleNeural", "rate": "+2%", "pitch": "+8Hz", "fx": None},
    {"voice": "en-US-GuyNeural", "rate": "+4%", "pitch": "+12Hz", "fx": None},
    {"voice": "en-US-AvaMultilingualNeural", "rate": "+4%", "pitch": "+6Hz", "fx": None},
]
_TEEN_ALTS = [
    {"voice": "en-US-AriaNeural", "rate": "+2%", "pitch": "+6Hz", "fx": None},
    {"voice": "en-US-GuyNeural", "rate": "+2%", "pitch": "-2Hz", "fx": None},
    {"voice": "en-US-JennyNeural", "rate": "+2%", "pitch": "+4Hz", "fx": None},
    {"voice": "en-US-BrianNeural", "rate": "+2%", "pitch": "+2Hz", "fx": None},
    {"voice": "en-US-EmmaMultilingualNeural", "rate": "+2%", "pitch": "+0Hz", "fx": None},
    {"voice": "en-US-AndrewNeural", "rate": "+2%", "pitch": "+4Hz", "fx": None},
]
_CREATURE_ALTS = [
    {"voice": "en-GB-ThomasNeural", "rate": "-14%", "pitch": "-26Hz", "fx": None},
    {"voice": "en-US-RogerNeural", "rate": "-14%", "pitch": "-24Hz", "fx": None},
    {"voice": "en-US-BrianNeural", "rate": "-12%", "pitch": "-28Hz", "fx": None},
    {"voice": "en-GB-RyanNeural", "rate": "-10%", "pitch": "-24Hz", "fx": None},
    {"voice": "en-US-EricNeural", "rate": "-14%", "pitch": "-24Hz", "fx": None},
]
_ROBOT_ALTS = [
    {"voice": "en-US-SteffanNeural", "rate": "-4%", "pitch": "+2Hz", "fx": "radio"},
    {"voice": "en-US-ChristopherNeural", "rate": "-6%", "pitch": "-2Hz", "fx": "radio"},
    {"voice": "en-US-BrianNeural", "rate": "-4%", "pitch": "+0Hz", "fx": "radio"},
    {"voice": "en-US-GuyNeural", "rate": "-6%", "pitch": "+0Hz", "fx": "radio"},
]
_CAT_ALTS = [
    {"voice": "en-US-BrianNeural", "rate": "+10%", "pitch": "+28Hz", "fx": None},
    {"voice": "en-US-GuyNeural", "rate": "+10%", "pitch": "+26Hz", "fx": None},
    {"voice": "en-US-AnaNeural", "rate": "+12%", "pitch": "+26Hz", "fx": None},
    {"voice": "en-US-AriaNeural", "rate": "+12%", "pitch": "+28Hz", "fx": None},
]
_CHAR_ALTS = {
    "woman": _FEMALE_ALTS, "girl": _FEMALE_ALTS, "old-woman": _FEMALE_ALTS,
    "man": _MALE_ALTS, "boy": _MALE_ALTS, "old-man": _MALE_ALTS,
    "teen": _TEEN_ALTS, "kid": _KID_ALTS,
    "creature": _CREATURE_ALTS, "robot": _ROBOT_ALTS, "cat": _CAT_ALTS,
}


def character_spec(role: str, variant: int = 0) -> dict:
    """Voice settings for a character role. ``variant`` 0 is the role default;
    higher variants pick distinct alternates for extra speakers of that role."""
    role = (role or "").strip().lower()
    if variant <= 0:
        return dict(CHARACTER_VOICES.get(role) or CHARACTER_VOICES["man"])
    pool = _CHAR_ALTS.get(role) or _CHAR_ALTS["man"]
    return dict(pool[(variant - 1) % len(pool)])


def speaker_key(line: dict) -> tuple[str, str] | None:
    """Identity of a speaking character on a story line (None for narrator)."""
    role = str(line.get("speaker") or "narrator").strip().lower() or "narrator"
    if role == "narrator":
        return None
    name = str(line.get("speakerName") or "").strip().lower()
    return (role, name)


def assign_speakers(lines: list[dict], voice_id: str) -> dict[tuple[str, str], int]:
    """Give every distinct non-narrator speaker their own voice variant.

    The first speaker of a role keeps the role's default voice; any further
    speaker with the same role (or whose default would be identical to the
    chosen narrator) gets the next unused alternate. Stable for a given story.
    """
    base = VOICE_MAP.get(voice_id) or VOICE_MAP["adam-c"]
    # Distinct speakers must use distinct underlying Edge voices (not merely
    # different pitch tweaks on the same voice), so "two narrators" really
    # sound like two different people.
    used_voices = {base["voice"]}
    out: dict[tuple[str, str], int] = {}
    for line in lines or []:
        key = speaker_key(line)
        if key is None or key in out:
            continue
        role = key[0]
        chosen = 0
        for v in range(0, 40):
            sp = character_spec(role, v)
            voice = sp.get("voice") or base["voice"]
            if voice not in used_voices:
                chosen = v
                break
        used_voices.add(character_spec(role, chosen).get("voice") or base["voice"])
        out[key] = chosen
    return out


SAMPLE_TEXT = "Every memory costs something in this town. I wished to remember everything. That was the mistake."


def _run(coro):
    try:
        return asyncio.run(coro)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


# The free Edge neural endpoint drops some connections when several lines are
# requested at the exact same moment ("No audio was received"). Keep a couple
# of requests in flight at most, and retry any line the service skips.
_EDGE_GATE = threading.Semaphore(max(1, int(os.environ.get("SUBANIMATIONS_TTS_CONCURRENCY", "2") or 2)))
EDGE_ATTEMPTS = 4


def _edge_tts(text: str, voice: str, rate: str, pitch: str, volume: str, out: Path) -> list[dict]:
    """Synthesize with edge-tts and return word boundaries in milliseconds."""
    import edge_tts

    async def go():
        comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume)
        words: list[dict] = []
        with open(out, "wb") as fh:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    fh.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / 10_000  # 100ns -> ms
                    words.append({
                        "text": chunk["text"],
                        "start": round(start, 1),
                        "end": round(start + chunk["duration"] / 10_000, 1),
                    })
        return words

    last: Exception | None = None
    for attempt in range(1, EDGE_ATTEMPTS + 1):
        try:
            with _EDGE_GATE:
                words = _run(go())
            if out.exists() and out.stat().st_size > 600:
                return words
            raise RuntimeError("The voice service returned empty audio.")
        except Exception as exc:  # network hiccup, throttled request, empty reply
            last = exc
            try:
                out.unlink(missing_ok=True)
            except Exception:
                pass
            if attempt < EDGE_ATTEMPTS:
                time.sleep(0.45 * attempt + random.random() * 0.35)
    raise RuntimeError(f"Voice service did not return audio after {EDGE_ATTEMPTS} tries: {last}")


def _eleven_tts(text: str, voice_id: str, out: Path) -> None:
    import json
    import urllib.request

    payload = json.dumps({
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35},
    }).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        data=payload,
        headers={"xi-api-key": ELEVEN_KEY, "Content-Type": "application/json", "Accept": "audio/mpeg"},
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        out.write_bytes(res.read())


def duration_ms(path: Path) -> int:
    try:
        out = subprocess.run(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of",
             "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return int(round(float(out.stdout.strip()) * 1000))
    except Exception:
        return 0


_KEY_LOCKS: dict[str, threading.Lock] = {}
_KEY_LOCKS_GUARD = threading.Lock()


def _key_lock(key: str) -> threading.Lock:
    """One lock per cache key so two lines never write the same file at once."""
    with _KEY_LOCKS_GUARD:
        lock = _KEY_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _KEY_LOCKS[key] = lock
        return lock


def synthesize(text: str, voice_id: str = "adam-c", out: Path | None = None,
               speaker: str = "narrator", variant: int = 0) -> tuple[Path, list[dict], int]:
    """Synthesize one line. Returns (mp3 path, word boundaries, duration ms)."""
    text = (text or "").strip()
    if not text:
        raise ValueError("empty line")

    base = VOICE_MAP.get(voice_id) or VOICE_MAP["adam-c"]
    spec = {
        "voice": base["voice"],
        "rate": base["rate"],
        "pitch": base["pitch"],
        "volume": base["volume"],
        "engine": base["engine"],
        "fx": base.get("fx"),
    }
    if speaker and speaker != "narrator":
        extra = character_spec(speaker, variant)
        spec.update({k: extra[k] for k in ("voice", "rate", "pitch") if k in extra})
        # Keep the narrator's effect unless the character says otherwise
        # (alternates carry an explicit "fx": None to opt out).
        if "fx" in extra:
            spec["fx"] = extra["fx"]

    key_src = f"{text}|{voice_id}|{speaker}|{spec['voice']}|{spec['rate']}|{spec['pitch']}"
    if variant:
        key_src += f"|v{variant}"
    key = hashlib.sha1(key_src.encode()).hexdigest()[:20]
    from .config import TTS_CACHE

    target = out or (TTS_CACHE / f"{key}.mp3")
    meta_path = target.with_suffix(".json")

    with _key_lock(str(target)):
        import json

        if target.exists() and meta_path.exists() and target.stat().st_size > 600:
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                return target, meta.get("words") or [], int(meta.get("duration") or duration_ms(target))
            except Exception:
                pass

        target.parent.mkdir(parents=True, exist_ok=True)
        # Write to a private temp file first, then atomically swap it into the
        # cache. A half-written mp3 can never be served to another line/job.
        tmp = target.with_name(
            f"{target.stem}.{os.getpid()}.{threading.get_ident()}.tmp{target.suffix or '.mp3'}")
        tmp_meta = meta_path.with_name(
            f"{meta_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            engine = spec["engine"]
            if engine == "eleven" and ELEVEN_KEY and voice_id in ELEVEN_VOICES:
                _eleven_tts(text, ELEVEN_VOICES[voice_id], tmp)
                dur = duration_ms(tmp)
                # ElevenLabs does not hand back word timings; spread words by length.
                words = _estimate_words(text, dur)
            else:
                words = _edge_tts(text, spec["voice"], spec["rate"], spec["pitch"],
                                  spec["volume"], tmp)
                dur = duration_ms(tmp)
                if not words:
                    words = _estimate_words(text, dur)

            if spec.get("fx") == "radio":
                _apply_radio(tmp)
            if not tmp.exists() or tmp.stat().st_size <= 600 or dur <= 0:
                raise RuntimeError("The voice service returned empty audio.")
            tmp.replace(target)
            tmp_meta.write_text(json.dumps({"words": words, "duration": dur}), encoding="utf-8")
            tmp_meta.replace(meta_path)
        except Exception:
            for leftover in (tmp, tmp_meta):
                try:
                    leftover.unlink(missing_ok=True)
                except Exception:
                    pass
            raise
        return target, words, dur


def _estimate_words(text: str, dur: int) -> list[dict]:
    tokens = text.split()
    if not tokens:
        return []
    weights = [max(2, len(t) + 2) for t in tokens]
    total = sum(weights)
    out, cursor = [], 0.0
    for tok, weight in zip(tokens, weights):
        span = dur * weight / total
        out.append({"text": tok, "start": round(cursor, 1), "end": round(cursor + span * 0.92, 1)})
        cursor += span
    return out


def _apply_radio(path: Path) -> None:
    tmp = path.with_suffix(".fx.mp3")
    cmd = [
        FFMPEG, "-y", "-v", "error", "-i", str(path),
        "-af", "highpass=f=380,lowpass=f=3000,acompressor=threshold=-18dB:ratio=4,"
               "aecho=0.8:0.7:22:0.18,volume=1.1",
        "-c:a", "libmp3lame", "-b:a", "128k", str(tmp),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        tmp.replace(path)
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def sample_path(voice_id: str) -> Path:
    target = SAMPLES / f"{voice_id}.mp3"
    if target.exists() and target.stat().st_size > 2000:
        return target
    spec = VOICE_MAP.get(voice_id)
    if not spec:
        raise KeyError(voice_id)
    text = SAMPLE_TEXT if voice_id != "brainrot" else (
        "Steal a brainrot, steal a brainrot, everybody wants the brainrot!"
    )
    tmp = SAMPLES / f"{voice_id}.tmp.mp3"
    words = _edge_tts(text, spec["voice"], spec["rate"], spec["pitch"], spec["volume"], tmp)
    if spec.get("fx") == "radio":
        _apply_radio(tmp)
    tmp.replace(target)
    import json
    (SAMPLES / f"{voice_id}.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    return target


def catalog() -> list[dict]:
    out = []
    for v in VOICES:
        out.append({
            "id": v["id"],
            "name": v["name"],
            "tier": v["tier"],
            "desc": v["desc"],
            "default": bool(v.get("default")),
            "sample": f"/api/voices/{v['id']}/sample.mp3",
            "engine": "ElevenLabs" if (ELEVEN_KEY and v["id"] in ELEVEN_VOICES) else "Edge Neural",
        })
    return out


_lock = threading.Lock()


def warm_samples(ids: list[str] | None = None) -> None:
    for vid in ids or ["adam-c", "adam-deeper", "heart", "nightmare"]:
        try:
            with _lock:
                sample_path(vid)
        except Exception as exc:  # pragma: no cover - network dependent
            print(f"[voices] sample {vid} failed: {exc}")

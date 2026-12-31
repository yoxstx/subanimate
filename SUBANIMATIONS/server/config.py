"""Configuration and shared paths for the SUBANIMATIONS server."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
VIDEOS = DATA / "videos"
FRAMES = DATA / "frames"
TTS_CACHE = DATA / "tts"
SAMPLES = TTS_CACHE / "samples"
THUMBS = DATA / "thumbs"
STUDIO = DATA / "studio"
PLUGIN_DIR = ROOT / "plugin"
FONTS = ROOT / "assets" / "fonts"
STATIC = ROOT


def _load_dotenv(path: Path) -> None:
    """Read optional KEY=value pairs from the project .env (no dependency)."""
    if not path.exists():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[7:].strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception:
        pass


_load_dotenv(ROOT / ".env")

# Backward compatibility: existing .env files may still use the old ROSHOT_*
# names. Copy them onto the new SUBANIMATIONS_* names when unset.
for _old, _value in list(os.environ.items()):
    if _old.startswith("ROSHOT_"):
        os.environ.setdefault("SUBANIMATIONS_" + _old[len("ROSHOT_"):], _value)

for _p in (DATA, VIDEOS, FRAMES, TTS_CACHE, SAMPLES, THUMBS, STUDIO):
    _p.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("SUBANIMATIONS_DB", DATA / "subanimations.db"))

# Tooling -------------------------------------------------------------------
def _local_bin(name: str) -> str:
    """Copy the bundled ffmpeg out of OneDrive/sync folders before use.

    Launching a 110 MB exe straight from a synced folder costs ~10 seconds per
    call on Windows, which dominates render time. A local cache copy starts in
    about 0.3 s.
    """
    src = ROOT / "tools" / "bin" / (name + ".exe")
    if not src.exists():
        return name
    import shutil
    import sys
    import tempfile

    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "SUBANIMATIONS" / "bin"
        dst = base / (name + ".exe")
        try:
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                base.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            return str(dst)
        except Exception:
            return str(src)
    return str(src)


FFMPEG = os.environ.get("SUBANIMATIONS_FFMPEG", _local_bin("ffmpeg"))
FFPROBE = os.environ.get("SUBANIMATIONS_FFPROBE", _local_bin("ffprobe"))

# Product rules -------------------------------------------------------------
# SUBANIMATIONS is free while it is in beta. Nothing is gated: no credits are spent,
# no watermark is added and there is no trial clock. Set SUBANIMATIONS_FREE=0 to turn
# the credit system back on.
FREE_MODE = os.environ.get("SUBANIMATIONS_FREE", "1").strip().lower() not in {"0", "false", "no", "off"}

CREDITS_PER_AI_VIDEO = 100
CREDITS_PER_SCRIPT_VIDEO = 70
FREE_CREDITS = 100         # one free video on the house
FREE_REFILL_DAYS = 7       # then one free video a week
FREE_REFILL_CREDITS = 100

# Plans are priced by the credit bundle, not by a per-video discount, so the
# quoted "about $x a video" numbers on the site stay true for every render.
PLAN_DISCOUNT = {"free": 0.0, "starter": 0.0, "creator": 0.0, "studio": 0.0}

PLANS = {
    "starter": {"name": "Starter", "price": 1499, "credits": 1250, "kind": "plan"},
    "creator": {"name": "Creator", "price": 2999, "credits": 3000, "kind": "plan"},
    "studio": {"name": "Studio", "price": 7999, "credits": 9500, "kind": "plan"},
    "pack_small": {"name": "Small pack", "price": 1499, "credits": 1250, "kind": "pack"},
    "pack_large": {"name": "Large pack", "price": 3499, "credits": 3750, "kind": "pack"},
    "pack_try": {"name": "375 credits", "price": 599, "credits": 375, "kind": "pack"},
}

# Secrets -------------------------------------------------------------------
SECRET_FILE = DATA / "secret.key"


def secret_key() -> str:
    if os.environ.get("SUBANIMATIONS_SECRET"):
        return os.environ["SUBANIMATIONS_SECRET"]
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()
    import secrets

    value = secrets.token_hex(32)
    SECRET_FILE.write_text(value, encoding="utf-8")
    return value


HOST = os.environ.get("SUBANIMATIONS_HOST", "127.0.0.1")
PORT = int(os.environ.get("SUBANIMATIONS_PORT", "4173"))
PUBLIC_URL = os.environ.get("SUBANIMATIONS_PUBLIC_URL", f"http://{HOST}:{PORT}")

# Render defaults -----------------------------------------------------------
WIDTH, HEIGHT = 1080, 1920
FPS = 30
STUDIO_FPS = 6              # frames per second captured by the Studio plugin
STUDIO_W, STUDIO_H = 432, 768  # capture size sent from Studio (upscaled on render)
SUPERSAMPLE = 1.25          # scene plates are rendered larger for ken-burns room
SHOT_LEAD = 0.35            # silence before a line
SHOT_TAIL = 0.55            # silence after a line
MIN_SHOT = 2.3
# Kept for reference only: a shot's duration is never capped below its own
# narration any more (see render.prepare), otherwise the next line starts
# talking while the previous speaker is still mid-sentence.
MAX_SHOT = 4.6
MAX_SCRIPT_LINES = 14

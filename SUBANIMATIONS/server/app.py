"""SUBANIMATIONS application server."""
from __future__ import annotations

import base64
import binascii
import json
import os
import queue
import random
import re
import secrets
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from flask import (
    Flask, abort, jsonify, redirect, request, send_file, send_from_directory, session, url_for,
)

from . import auth, db, editor, story as story_mod, voices
from .config import (
    CREDITS_PER_AI_VIDEO, CREDITS_PER_SCRIPT_VIDEO, FFMPEG, FREE_CREDITS, FREE_MODE, HEIGHT, PLANS,
    PLAN_DISCOUNT, PLUGIN_DIR, PUBLIC_URL, ROOT, STUDIO, STUDIO_FPS, STUDIO_H, STUDIO_W, VIDEOS,
    WIDTH, secret_key,
)
from . import render as render_mod

app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,
    MAX_CONTENT_LENGTH=64 * 1024 * 1024,
)

db.init()


def seed_demos() -> None:
    """Register any demo renders that exist on disk so they are servable."""
    for folder in VIDEOS.iterdir() if VIDEOS.exists() else []:
        code = folder.name
        final = folder / "final.mp4"
        if not final.exists() or db.get_video(code):
            continue
        meta = {}
        meta_path = folder / "meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        db.add_video(
            code, "demo", None, meta.get("title", "SUBANIMATIONS demo"),
            str(final), "poster.jpg", float(meta.get("duration") or 0),
            final.stat().st_size, bool(meta.get("watermark")),
        )


seed_demos()
db.fail_unfinished_jobs()

# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CREATOR_CODES = {"SUBANIMATIONS15": 0.15, "VIRAL10": 0.10, "TIKTOK20": 0.20, "STUDIO5": 0.05}


def new_code() -> str:
    for _ in range(20):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not db.get_video(code):
            return code
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


def json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _normalise_origin(value: str) -> str:
    value = (value or "").strip().rstrip("/")
    if not value:
        return ""
    if "://" not in value:
        value = "https://" + value
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"


def same_origin() -> bool:
    """Accept the backend's own origin, the public site, and the Worker proxy.

    When Cloudflare forwards /api/* to this server the browser's Origin is the
    public Worker/custom domain, while request.host_url is the backend host.
    The Worker sends the public host/protocol in X-Forwarded-Host/Proto; the
    configured PUBLIC_URL is accepted as well so direct and proxied use both
    pass this CSRF check.
    """
    origin = request.headers.get("Origin")
    if not origin:
        return True
    wanted = _normalise_origin(origin)
    if not wanted:
        return False
    candidates = {request.host_url}
    forwarded_host = (request.headers.get("X-Forwarded-Host") or "").split(",")[0].strip()
    forwarded_proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
    if forwarded_host:
        proto = forwarded_proto if forwarded_proto in ("http", "https") else request.scheme
        candidates.add(f"{proto}://{forwarded_host}")
    if PUBLIC_URL:
        candidates.add(PUBLIC_URL)
    return any(_normalise_origin(candidate) == wanted for candidate in candidates if candidate)


@app.before_request
def _guard():
    if request.path.startswith("/api/") and request.method in ("POST", "PUT", "DELETE", "PATCH"):
        if not same_origin():
            return jsonify(error="Bad origin"), 403
    return None


@app.after_request
def _headers(res):
    res.headers.setdefault("X-Content-Type-Options", "nosniff")
    res.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.path.startswith("/api/") or request.path.startswith("/media/"):
        res.headers["Cache-Control"] = "no-store" if request.path.startswith("/api/") else "public, max-age=31536000"
    return res


def me_or_guest():
    user = auth.current_user()
    if not user:
        auth.ensure_guest()
        user = auth.current_user()
    return user


def cost_for(user, mode: str) -> int:
    if FREE_MODE:
        return 0
    base = CREDITS_PER_SCRIPT_VIDEO if mode == "script" else CREDITS_PER_AI_VIDEO
    discount = PLAN_DISCOUNT.get(user["plan"], 0.0)
    return max(1, int(round(base * (1 - discount))))


def valid_creator(code: str | None) -> tuple[float, str]:
    code = (code or "").strip().upper()
    if not code:
        return 0.0, ""
    if code in CREATOR_CODES:
        return CREATOR_CODES[code], code
    return -1.0, code


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

@app.get("/")
@app.get("/index.html")
def home():
    return send_from_directory(ROOT, "index.html")


@app.get("/styles.css")
def styles():
    return send_from_directory(ROOT, "styles.css")


@app.get("/main.js")
def mainjs():
    return send_from_directory(ROOT, "main.js")


@app.get("/assets/<path:rest>")
def assets(rest: str):
    return send_from_directory(ROOT / "assets", rest)


@app.get("/get")
@app.get("/account")
@app.get("/pricing")
@app.get("/terms")
@app.get("/privacy")
@app.get("/refunds")
@app.get("/press")
def anchors():
    path = request.path.strip("/")
    if path in ("terms", "privacy", "refunds", "press"):
        return send_from_directory(ROOT / "legal", f"{path}.html")
    return redirect("/#" + path)


@app.get("/v/<code>")
def watch_page(code: str):
    row = db.get_video(code)
    if not row:
        return send_from_directory(ROOT / "legal", "missing.html"), 404
    video = db.video_public(row)
    html = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(video['title'])} · SUBANIMATIONS</title>
<meta property="og:title" content="{_esc(video['title'])}">
<meta property="og:video" content="{PUBLIC_URL}{video['src']}">
<link rel="stylesheet" href="/styles.css">
<style>
body{{display:grid;place-items:center;min-height:100dvh;padding:24px}}
.watch{{width:min(420px,100%)}}
.watch video{{width:100%;border-radius:18px;background:#000;display:block}}
.watch h1{{font-size:26px;margin:18px 0 6px}}
.watch p{{color:var(--muted);margin:0 0 18px}}
.watch__row{{display:flex;gap:10px;flex-wrap:wrap}}
.watch__code{{font:700 18px/1 var(--body);letter-spacing:.22em;background:#1A191F;border:1px solid var(--line);
border-radius:12px;padding:14px 18px;color:var(--text)}}
</style></head>
<body><main class="watch">
<video src="{video['src']}" poster="{video['poster'] or ''}" controls playsinline preload="metadata"></video>
<h1>{_esc(video['title'])}</h1>
<p>{video['duration']:.0f}s · 1080 × 1920 · code {video['code']}</p>
<div class="watch__row">
  <a class="btn btn--fire" href="{video['src']}" download="{video['code']}.mp4"><span class="btn__label">Download</span></a>
  <a class="btn btn--quiet" href="/#pricing"><span class="btn__label">Make your own</span></a>
</div>
</main></body></html>"""
    return html


def _esc(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


@app.get("/plugin/<path:rest>")
def plugin_files(rest: str):
    return send_from_directory(PLUGIN_DIR, rest, as_attachment=rest.endswith(".lua"))


@app.get("/media/videos/<code>.mp4")
def media_video(code: str):
    row = db.get_video(code)
    if not row:
        abort(404)
    path = VIDEOS / code.upper() / "final.mp4"
    if not path.exists():
        abort(404)
    res = send_file(path, mimetype="video/mp4", conditional=True, max_age=86400)
    # Drop Flask's "inline; filename=final.mp4" so the browser uses the
    # <a download="..."> filename instead of saving every video as final.mp4.
    res.headers.pop("Content-Disposition", None)
    return res


@app.get("/media/thumbs/<code>.jpg")
def media_thumb(code: str):
    path = VIDEOS / code.upper() / "poster.jpg"
    if not path.exists():
        abort(404)
    return send_file(path, mimetype="image/jpeg", max_age=86400)


# Editor media: caption-free master, separated stems and uploaded audio tracks.
EDITOR_AUDIO_MIMES = {
    ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".ogg": "audio/ogg", ".aac": "audio/aac", ".flac": "audio/flac",
}


def _send_media(path: Path, mimetype: str):
    if not path.exists() or not path.is_file():
        abort(404)
    res = send_file(path, mimetype=mimetype, conditional=True, max_age=86400)
    res.headers.pop("Content-Disposition", None)
    return res


@app.get("/media/videos/<code>/clean.mp4")
def media_clean(code: str):
    folder = VIDEOS / code.upper()
    path = folder / "clean.mp4"
    if not path.exists():
        # Legacy videos only have the captioned final; the editor falls back to it.
        path = folder / "final.mp4"
    return _send_media(path, "video/mp4")


@app.get("/media/videos/<code>/stems/<name>")
def media_stem(code: str, name: str):
    if name not in ("voice.wav", "music.wav", "mix.wav"):
        abort(404)
    return _send_media(VIDEOS / code.upper() / "stems" / name, "audio/wav")


@app.get("/media/videos/<code>/audio/<name>")
def media_audio(code: str, name: str):
    safe = Path(name).name
    if safe != name or safe.startswith("."):
        abort(404)
    ext = Path(safe).suffix.lower()
    mime = EDITOR_AUDIO_MIMES.get(ext)
    if not mime:
        abort(404)
    return _send_media(VIDEOS / code.upper() / "audio" / safe, mime)


# --------------------------------------------------------------------------
# API: session, voices, pricing
# --------------------------------------------------------------------------

@app.get("/api/health")
def health():
    return jsonify(ok=True, service="subanimations", version=1, ffmpeg=Path(render_mod.FFMPEG).name)


@app.get("/api/me")
def api_me():
    user = me_or_guest()
    videos = [db.video_public(v) for v in db.user_videos(user["id"], 12)]
    payments = [db.payment_public(p) for p in db.user_payments(user["id"], 6)]
    link = db.user_link(user["id"])
    return jsonify(user=db.public_user(user), videos=videos, payments=payments,
                   pricing=_pricing_payload(), linked=bool(link and link["token"]),
                   hasPaid=db.has_purchases(user["id"]), freeMode=FREE_MODE)


def _pricing_payload():
    return {
        "creditsPerAiVideo": CREDITS_PER_AI_VIDEO,
        "creditsPerScriptVideo": CREDITS_PER_SCRIPT_VIDEO,
        "planDiscount": PLAN_DISCOUNT,
        "plans": PLANS,
        "creatorCodes": sorted(CREATOR_CODES),
        "freeCredits": FREE_CREDITS,
        "freeMode": FREE_MODE,
    }


@app.post("/api/auth/signup")
def api_signup():
    data = json_body()
    email = auth.normalize_email(data.get("email"))
    password = data.get("password") or ""
    name = (data.get("name") or "").strip()[:60]
    ip = request.remote_addr or "?"
    if not _rate_ok(f"signup:{ip}", 30, 3600):
        return jsonify(error="Too many sign-up attempts from this device. Try again later."), 429

    # One field at a time, in the order the form shows them, so the message
    # can point at the exact input that needs fixing.
    problem = auth.email_problem(email)
    suggestion = auth.email_suggestion(email)
    if problem:
        return jsonify(error=problem, field="email", suggestion=suggestion), 400
    if suggestion:
        fixed_local, _, fixed_domain = suggestion.rpartition("@")
        if fixed_domain != email.rpartition("@")[2]:
            return jsonify(
                error=f"Did you mean {suggestion}? That domain looks misspelled.",
                field="email", suggestion=suggestion,
            ), 400
    pw_problem = auth.password_problem(password, email=email)
    if pw_problem:
        return jsonify(error=pw_problem, field="password", score=auth.password_score(password)), 400
    if db.user_by_email(email):
        return jsonify(error="That email already has an account. Sign in instead.", field="email"), 409

    guest = auth.current_user()
    uid = db.create_user(email, name or email.split("@")[0], auth.hash_password(password), 0)
    if guest and not guest["email"]:
        # carry over the guest's free credits and history
        db.run("UPDATE users SET free_credits=?, paid_credits=? WHERE id=?",
               (guest["free_credits"], guest["paid_credits"], uid))
        db.run("UPDATE stories SET user_id=? WHERE user_id=?", (uid, guest["id"]))
        db.run("UPDATE jobs SET user_id=? WHERE user_id=?", (uid, guest["id"]))
        db.run("UPDATE videos SET user_id=? WHERE user_id=?", (uid, guest["id"]))
        db.run("UPDATE payments SET user_id=? WHERE user_id=?", (uid, guest["id"]))
        db.run("UPDATE ledger SET user_id=? WHERE user_id=?", (uid, guest["id"]))
        db.run("DELETE FROM users WHERE id=?", (guest["id"],))
    auth.login(uid)
    return jsonify(user=db.public_user(db.user_by_id(uid)), carriedGuest=bool(guest and not guest["email"]))


@app.post("/api/auth/login")
def api_login():
    data = json_body()
    email = auth.normalize_email(data.get("email"))
    password = data.get("password") or ""
    ip = request.remote_addr or "?"
    if not _rate_ok(f"login:{ip}", 40, 600):
        return jsonify(error="Too many sign-in attempts from this device. Wait a few minutes and try again."), 429
    if not email:
        return jsonify(error="Enter your email address.", field="email"), 400
    if email.count("@") != 1 or "." not in email.rpartition("@")[2]:
        return jsonify(error="That email address doesn't look right. Check for typos, like name@gmail.com.",
                       field="email", suggestion=auth.email_suggestion(email)), 400
    if not password:
        return jsonify(error="Enter your password.", field="password"), 400
    user = db.user_by_email(email)
    if not user:
        return jsonify(error="No account uses that email yet. Check the spelling or create an account.",
                       field="email", suggestion=auth.email_suggestion(email)), 404
    if not auth.check_password(password, user["pass_hash"]):
        return jsonify(error="That password is wrong. Try again.", field="password"), 401
    auth.login(user["id"])
    return jsonify(user=db.public_user(db.user_by_id(user["id"])))


@app.post("/api/auth/logout")
def api_logout():
    auth.logout()
    return jsonify(ok=True)


@app.get("/api/voices")
def api_voices():
    return jsonify(voices=voices.catalog(), sampleText=voices.SAMPLE_TEXT)


@app.get("/api/voices/<voice_id>/sample.mp3")
def api_voice_sample(voice_id: str):
    if voice_id not in voices.VOICE_MAP:
        abort(404)
    try:
        path = voices.sample_path(voice_id)
    except Exception as exc:
        return jsonify(error=f"Could not render that sample: {exc}"), 503
    return send_file(path, mimetype="audio/mpeg", max_age=86400)


# --------------------------------------------------------------------------
# API: stories + jobs
# --------------------------------------------------------------------------

_story_lock = {}
_rate = {}


def _rate_ok(key: str, limit: int, window: float) -> bool:
    now = time.time()
    bucket = _rate.setdefault(key, [])
    bucket[:] = [t for t in bucket if now - t < window]
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def _cast_list(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"\s*(?:,|;|&|\+|\band\b)\s*", value)
    if not isinstance(value, (list, tuple)):
        return []
    return [str(name).strip()[:20] for name in value if str(name).strip()][:3]


@app.post("/api/story")
def api_story():
    user = me_or_guest()
    data = json_body()
    prompt = (data.get("prompt") or "").strip()[:4000]
    mode = data.get("mode") if data.get("mode") in ("write", "script") else "write"
    if len(prompt) < 3:
        return jsonify(error="Give me at least a few words to work with."), 400
    if not _rate_ok(f"story:{user['id']}", 30, 600):
        return jsonify(error="Slow down a moment, then try again."), 429
    genre = data.get("genre")
    voice = data.get("voice") or "adam-deeper"
    if voice not in voices.VOICE_MAP:
        voice = "adam-deeper"
    try:
        payload = story_mod.generate(prompt, mode=mode, genre=genre, voice=voice,
                                     seed=data.get("seed"), cast_name=data.get("castName"),
                                     cast_names=_cast_list(data.get("cast")))
    except Exception as exc:
        return jsonify(error=f"Story engine error: {exc}"), 500
    sid = "st_" + secrets.token_hex(8)
    db.save_story(sid, user["id"], prompt, mode, payload["genre"], payload["title"], payload)
    return jsonify(id=sid, story=payload, estimate=story_mod.estimate_seconds(payload),
                   cost=cost_for(user, mode), credits=db.public_user(user)["credits"])


@app.patch("/api/story/<sid>")
def api_edit_story(sid: str):
    user = me_or_guest()
    row = db.get_story(sid)
    if not row:
        return jsonify(error="That story expired. Write it again."), 404
    if row["user_id"] not in (None, user["id"]):
        return jsonify(error="That story belongs to another account."), 403
    data = json_body()
    script = (data.get("script") or "").strip()[:4000]
    if len(script) < 3:
        return jsonify(error="Keep at least a few words in the script."), 400
    genre = data.get("genre") or row["genre"]
    try:
        payload = story_mod.generate(script, mode="script", genre=genre,
                                     voice=row["payload"].get("voice", "adam-deeper"),
                                     cast_name=data.get("castName"),
                                     cast_names=_cast_list(data.get("cast")))
    except Exception as exc:
        return jsonify(error=f"Script engine error: {exc}"), 500
    db.update_story(sid, payload["genre"], payload["title"], payload)
    return jsonify(id=sid, story=payload, estimate=story_mod.estimate_seconds(payload),
                   cost=cost_for(user, "script"), credits=db.public_user(user)["credits"])


@app.get("/api/story/<sid>")
def api_get_story(sid: str):
    row = db.get_story(sid)
    if not row:
        return jsonify(error="Story not found."), 404
    user = auth.current_user()
    if user and row["user_id"] not in (None, user["id"]):
        return jsonify(error="Story not found."), 404
    return jsonify(id=sid, story=row["payload"])


@app.post("/api/jobs")
def api_job():
    user = me_or_guest()
    data = json_body()
    sid = data.get("storyId")
    row = db.get_story(sid) if sid else None
    if not row:
        return jsonify(error="That story expired. Write it again."), 404
    if row["user_id"] not in (None, user["id"]):
        return jsonify(error="That story belongs to another account."), 403
    if not _rate_ok(f"job:{user['id']}", 12, 3600):
        return jsonify(error="You've queued a lot of renders. Try again in a bit."), 429
    story = row["payload"]
    mode = story.get("mode", "write")
    cost = cost_for(user, mode)
    voice = data.get("voice") or story.get("voice") or "adam-deeper"
    if voice not in voices.VOICE_MAP:
        voice = "adam-deeper"
    used_free = 0
    if cost:
        ok, used_free = db.spend_credits(user["id"], cost, f"render: {story['title']}")
        if not ok:
            return jsonify(error="Not enough credits.", credits=db.public_user(user)["credits"],
                           cost=cost, need=cost), 402
    jid = "job_" + secrets.token_hex(8)
    code = new_code()
    # Free beta: every render is unlimited and clean. With SUBANIMATIONS_FREE=0 a
    # purchase (pack or plan) removes the watermark for good.
    watermark = False if FREE_MODE else (
        not db.has_purchases(user["id"]) and user["plan"] == "free")
    fast = bool(data.get("fast"))
    db.create_job(jid, user["id"], sid, voice, cost, used_free, watermark, fast)
    db.update_job(jid, video_code=code)
    meta = {"story": story, "video": None, "shots": len(story.get("lines", [])), "code": code}
    db.update_job(jid, meta=json.dumps(meta))
    JOBS.put(jid)
    return jsonify(job=db.job_public(db.get_job(jid)), credits=db.public_user(db.user_by_id(user["id"]))["credits"])


@app.get("/api/jobs/<jid>")
def api_job_status(jid: str):
    user = auth.current_user()
    row = db.get_job(jid)
    if not row:
        return jsonify(error="Job not found."), 404
    if user and row["user_id"] != user["id"]:
        return jsonify(error="Job not found."), 404
    payload = db.job_public(row)
    if payload.get("status") == "done":
        video = db.get_video(row["video_code"])
        if video:
            payload["video"] = db.video_public(video)
    return jsonify(job=payload)


@app.get("/api/videos/<code>")
def api_video(code: str):
    row = db.get_video(code)
    if not row:
        return jsonify(error="No video with that code."), 404
    return jsonify(video=db.video_public(row))


@app.post("/api/redeem")
def api_redeem():
    data = json_body()
    code = (data.get("code") or "").strip().upper().replace(" ", "")
    row = db.get_video(code)
    if not row:
        return jsonify(error="No video with that code. Check the 6 characters and try again."), 404
    return jsonify(video=db.video_public(row))


@app.post("/api/videos/<code>/download")
def api_download(code: str):
    row = db.get_video(code)
    if not row:
        return jsonify(error="No video with that code."), 404
    db.bump_download(code)
    return jsonify(ok=True, downloads=row["downloads"] + 1)


# --------------------------------------------------------------------------
# API: checkout
# --------------------------------------------------------------------------

def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _card_brand(number: str) -> str:
    n = number.replace(" ", "")
    if n.startswith("4"):
        return "Visa"
    if re.match(r"^5[1-5]", n):
        return "Mastercard"
    if re.match(r"^3[47]", n):
        return "Amex"
    if n.startswith("6"):
        return "Discover"
    return "Card"


def _expiry_ok(value: str) -> bool:
    m = re.match(r"^\s*(\d{1,2})\s*/\s*(\d{2,4})\s*$", value or "")
    if not m:
        return False
    month, year = int(m.group(1)), int(m.group(2))
    if year < 100:
        year += 2000
    if not 1 <= month <= 12:
        return False
    now = time.localtime()
    return (year, month) >= (now.tm_year, now.tm_mon) and year <= now.tm_year + 20


@app.post("/api/checkout/quote")
def api_quote():
    user = me_or_guest()
    data = json_body()
    item = data.get("item") or ""
    plan = PLANS.get(item)
    if not plan:
        return jsonify(error="Unknown item."), 400
    discount, code = valid_creator(data.get("creatorCode"))
    if discount < 0:
        return jsonify(error="That creator code isn't active.", field="creatorCode"), 400
    credits = plan["credits"] + int(round(plan["credits"] * discount))
    total = plan["price"]
    return jsonify(item=item, name=plan["name"], kind=plan["kind"], price=total,
                   priceLabel=f"${total/100:,.2f}", credits=credits,
                   bonusCredits=credits - plan["credits"], creatorCode=code,
                   user=db.public_user(user))


@app.post("/api/checkout/pay")
def api_pay():
    user = me_or_guest()
    data = json_body()
    item = data.get("item") or ""
    plan = PLANS.get(item)
    if not plan:
        return jsonify(error="Unknown item."), 400
    card = data.get("card") or {}
    number = re.sub(r"\D", "", str(card.get("number") or ""))
    expiry = str(card.get("expiry") or "")
    cvc = re.sub(r"\D", "", str(card.get("cvc") or ""))
    name = str(card.get("name") or "").strip()
    creator_raw = data.get("creatorCode") or ""
    discount, creator = valid_creator(creator_raw)
    if discount < 0:
        return jsonify(error="That creator code isn't active.", field="creatorCode"), 400
    if not name or len(name) < 2:
        return jsonify(error="Enter the name on the card.", field="name"), 400
    if not _luhn(number):
        return jsonify(error="That card number doesn't look right.", field="number"), 400
    if not _expiry_ok(expiry):
        return jsonify(error="Use a future date in MM/YY format.", field="expiry"), 400
    if not 3 <= len(cvc) <= 4:
        return jsonify(error="The security code is 3 or 4 digits.", field="cvc"), 400
    if not _rate_ok(f"pay:{user['id']}", 8, 300):
        return jsonify(error="Too many attempts. Wait a minute and try again."), 429

    # Sandbox processor with the usual test-card behaviour.
    if number in ("4000000000000002", "4000000000009995", "4000000000000069"):
        reason = {
            "4000000000000002": "Your card was declined.",
            "4000000000009995": "Your card has insufficient funds.",
            "4000000000000069": "Your card has expired.",
        }[number]
        return jsonify(error=reason, field="number"), 402

    credits = plan["credits"] + int(round(plan["credits"] * discount))
    pid = "pay_" + secrets.token_hex(8)
    receipt = auth.new_receipt()
    kind = plan["kind"]
    label = plan["name"] + (" plan" if kind == "plan" else "")
    db.add_credits(user["id"], paid=credits, reason=f"purchase: {label}")
    if kind == "plan":
        renew = time.time() + 30 * 86400
        db.run("UPDATE users SET plan=?, plan_credits=?, plan_renews_at=? WHERE id=?",
               (item, plan["credits"], renew, user["id"]))
    db.add_payment(pid, user["id"], kind, label, plan["price"], credits, "paid", receipt,
                   number[-4:], creator, {"brand": _card_brand(number), "item": item,
                                          "creatorDiscount": discount})
    fresh = db.public_user(db.user_by_id(user["id"]))
    return jsonify(ok=True, receipt=receipt, credits=credits, plan=kind,
                   last4=number[-4:], brand=_card_brand(number), user=fresh,
                   item=label, amount=plan["price"] / 100,
                   creatorCode=creator, bonus=credits - plan["credits"])


@app.post("/api/account/cancel-plan")
def api_cancel_plan():
    user = me_or_guest()
    if user["plan"] == "free":
        return jsonify(error="You're on the free plan."), 400
    db.run("UPDATE users SET plan='free', plan_credits=0, plan_renews_at=NULL WHERE id=?", (user["id"],))
    return jsonify(ok=True, user=db.public_user(db.user_by_id(user["id"])))


# --------------------------------------------------------------------------
# API: Roblox Studio plugin linking + contact
# --------------------------------------------------------------------------

LINK_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@app.post("/api/plugin/code")
def api_plugin_code():
    user = me_or_guest()
    if not user:
        return jsonify(error="Start a session first."), 400
    code = "".join(secrets.choice(LINK_ALPHABET) for _ in range(6))
    db.create_plugin_code(code, user["id"])
    return jsonify(code=code, expiresIn=900,
                   steps=["Open Roblox Studio.", "Open Plugins → SUBANIMATIONS.",
                          "Press Link account and type this code."])


@app.post("/api/plugin/connect")
def api_plugin_connect():
    data = json_body()
    code = (data.get("code") or "").strip().upper().replace(" ", "").replace("-", "")
    row = db.plugin_code_owner(code)
    if not row:
        return jsonify(error="That code isn't valid. Press Link account on the site for a new one."), 404
    if time.time() - float(row["created_at"]) > 900:
        return jsonify(error="That code expired. Press Link account on the site for a new one."), 410
    token = secrets.token_urlsafe(32)
    db.attach_plugin_token(code, token)
    db.consume_plugin_code(code)
    user = db.user_by_id(row["user_id"])
    return jsonify(ok=True, token=token, user=db.public_user(user),
                   pricing=_pricing_payload(), voices=voices.catalog(), freeMode=FREE_MODE)


@app.get("/api/plugin/me")
def api_plugin_me():
    user = auth.current_user()
    if not user:
        return jsonify(error="Not linked. Press Link account in the plugin."), 401
    return jsonify(user=db.public_user(user),
                   videos=[db.video_public(v) for v in db.user_videos(user["id"], 20)],
                   pricing=_pricing_payload(), freeMode=FREE_MODE,
                   studio={"fps": STUDIO_FPS, "width": STUDIO_W, "height": STUDIO_H})


@app.post("/api/plugin/unlink")
def api_plugin_unlink():
    user = auth.current_user()
    if not user:
        return jsonify(ok=True)
    db.delete_link(user["id"])
    return jsonify(ok=True)


@app.post("/api/contact")
def api_contact():
    user = auth.current_user()
    data = json_body()
    body = (data.get("body") or "").strip()
    email = (data.get("email") or (user["email"] if user else "") or "").strip().lower()
    name = (data.get("name") or (user["name"] if user else "") or "").strip()
    subject = (data.get("subject") or "Website message").strip()
    if len(body) < 5:
        return jsonify(error="Write a message first.", field="body"), 400
    if email:
        email_issue = auth.email_problem(email)
        if email_issue:
            return jsonify(error=email_issue, field="email", suggestion=auth.email_suggestion(email)), 400
    if not _rate_ok(f"contact:{user['id'] if user else request.remote_addr}", 4, 600):
        return jsonify(error="Too many messages. Try again in a few minutes."), 429
    db.add_message(user["id"] if user else None, name, email, subject, body)
    return jsonify(ok=True, message="Message sent. We reply to the email on your account.")


# --------------------------------------------------------------------------
# API: video editor (subtitles, audio tracks, trim/split, export)
# --------------------------------------------------------------------------

def _editor_video(code: str):
    code = str(code or "").upper()
    row = db.get_video(code)
    folder = VIDEOS / code
    if not folder.exists() or not (folder / "final.mp4").exists():
        return None, None
    return row, folder


def _can_edit(user, row) -> bool:
    """Demo videos (no owner) are open to everyone; personal videos only to their owner."""
    if row is None or row["user_id"] is None:
        return True
    return bool(user and row["user_id"] == user["id"])


def _editor_project_public(code: str, project: dict) -> dict:
    code = code.upper()
    out = dict(project)
    out["audio"] = [editor.public_track(code, t) for t in project.get("audio") or []]
    folder = editor.vdir(code)
    out["hasClean"] = (folder / "clean.mp4").exists()
    out["hasStems"] = (folder / "stems" / "voice.wav").exists() or (folder / "stems" / "mix.wav").exists()
    out["master"] = f"/media/videos/{code}/clean.mp4" if out["hasClean"] else f"/media/videos/{code}.mp4"
    out["src"] = f"/media/videos/{code}.mp4"
    out["poster"] = f"/media/thumbs/{code}.jpg"
    out["edited"] = editor.timeline_duration(project)
    return out


@app.get("/api/videos/<code>/edit")
def api_edit_get(code: str):
    row, folder = _editor_video(code)
    if not folder:
        return jsonify(error="No video with that code."), 404
    code = code.upper()
    if not _can_edit(auth.current_user(), row):
        return jsonify(error="That video belongs to another account. Open it from the account that made it."), 403
    project = editor.ensure_project(code)
    if not project:
        return jsonify(error="That video could not be opened in the editor."), 500
    return jsonify(project=_editor_project_public(code, project),
                   video=db.video_public(row) if row else None)


@app.patch("/api/videos/<code>/edit")
def api_edit_save(code: str):
    row, folder = _editor_video(code)
    if not folder:
        return jsonify(error="No video with that code."), 404
    code = code.upper()
    if not _can_edit(auth.current_user(), row):
        return jsonify(error="That video belongs to another account."), 403
    data = json_body()
    source = data.get("project") if isinstance(data.get("project"), dict) else data
    current = editor.ensure_project(code) or {}
    # A save may carry only one part (for example just the subtitles); keep the rest.
    merged = dict(current)
    for key in ("title", "clips", "audio", "captions", "subtitleStyle"):
        if key in source:
            merged[key] = source[key]
    project = editor.sanitize_project(code, merged)
    editor.save_project(code, project)
    return jsonify(project=_editor_project_public(code, project))


@app.post("/api/videos/<code>/export")
def api_edit_export(code: str):
    row, folder = _editor_video(code)
    if not folder:
        return jsonify(error="No video with that code."), 404
    code = code.upper()
    user = me_or_guest()
    if not _can_edit(user, row):
        return jsonify(error="That video belongs to another account."), 403
    if not _rate_ok(f"export:{user['id']}", 40, 3600):
        return jsonify(error="You've exported a lot of edits. Try again in a bit."), 429
    data = json_body()
    source = data.get("project") if isinstance(data.get("project"), dict) else None
    if source is None:
        source = editor.load_project(code) or editor.ensure_project(code) or {}
    project = editor.sanitize_project(code, source)
    total = editor.timeline_duration(project)
    if total < 0.3:
        return jsonify(error="The edited video is too short. Keep at least one clip on the timeline."), 400
    if total > float(project.get("duration") or 0) + 0.25:
        return jsonify(error="The clip list is longer than the original video."), 400
    editor.save_project(code, project)
    jid = "job_" + secrets.token_hex(8)
    out_code = new_code()
    db.create_job(jid, user["id"], "", "", 0, 0, False, bool(data.get("fast")), kind="export",
                  source_code=code, stage="Queued for export")
    db.update_job(jid, video_code=out_code,
                  meta=json.dumps({"title": project.get("title") or "Untitled", "code": out_code, "editOf": code}))
    JOBS.put(jid)
    return jsonify(job=db.job_public(db.get_job(jid)))


@app.post("/api/videos/<code>/editor/audio")
def api_edit_audio(code: str):
    row, folder = _editor_video(code)
    if not folder:
        return jsonify(error="No video with that code."), 404
    code = code.upper()
    user = me_or_guest()
    if not _can_edit(user, row):
        return jsonify(error="That video belongs to another account."), 403
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return jsonify(error="Choose an audio file first."), 400
    original = re.split(r"[\\/]", upload.filename)[-1] or "audio"
    ext = Path(original).suffix.lower()
    if ext not in editor.AUDIO_EXTS:
        return jsonify(error="Use an MP3, WAV, M4A, OGG, AAC or FLAC file."), 400
    raw = upload.read(editor.MAX_FILE_BYTES + 1)
    if not raw:
        return jsonify(error="That file is empty."), 400
    if len(raw) > editor.MAX_FILE_BYTES:
        return jsonify(error="That audio file is over 40 MB. Trim it or pick a smaller file."), 413
    audio_dir = folder / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    aid = "a" + secrets.token_hex(4)
    tmp_in = audio_dir / f".{aid}{ext}"
    wav = audio_dir / f"{aid}.wav"
    tmp_in.write_bytes(raw)
    try:
        res = render_mod._run(
            [FFMPEG, "-y", "-v", "error", "-i", str(tmp_in), "-vn", "-ac", "2", "-ar", "44100",
             "-c:a", "pcm_s16le", str(wav)], timeout=180)
        if res.returncode != 0 or not wav.exists() or wav.stat().st_size < 2000:
            raise RuntimeError("Could not read audio from that file. Try MP3 or WAV.")
    except Exception as exc:
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass
        return jsonify(error=f"That audio could not be added: {str(exc)[:140]}"), 400
    finally:
        try:
            tmp_in.unlink(missing_ok=True)
        except Exception:
            pass
    duration = round(min(3600.0, editor._probe_duration(wav)), 3)
    if duration < 0.15:
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass
        return jsonify(error="That file is too short to use as an audio track."), 400
    project = editor.ensure_project(code) or {}
    track = {
        "id": aid, "kind": "custom", "name": original[:80] or "Uploaded audio",
        "file": wav.name, "duration": duration,
        "volume": round(editor._num(request.form.get("volume"), 1.0, 0.0, 2.0), 2),
        "muted": False, "start": 0.0, "custom": True,
    }
    raw_project = dict(project)
    raw_project["audio"] = list(project.get("audio") or []) + [track]
    saved = editor.sanitize_project(code, raw_project)
    editor.save_project(code, saved)
    saved_track = next((t for t in saved.get("audio") or [] if t.get("file") == wav.name), track)
    return jsonify(track=editor.public_track(code, saved_track),
                   project=_editor_project_public(code, saved))


@app.delete("/api/videos/<code>/editor/audio/<aid>")
def api_edit_audio_delete(code: str, aid: str):
    row, folder = _editor_video(code)
    if not folder:
        return jsonify(error="No video with that code."), 404
    code = code.upper()
    if not _can_edit(auth.current_user(), row):
        return jsonify(error="That video belongs to another account."), 403
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,32}", aid or ""):
        return jsonify(error="Unknown audio track."), 400
    project = editor.ensure_project(code) or {}
    project["audio"] = [t for t in project.get("audio") or []
                        if not (t.get("kind") == "custom" and t.get("id") == aid)]
    saved = editor.sanitize_project(code, project)
    editor.save_project(code, saved)
    audio_dir = folder / "audio"
    if audio_dir.exists():
        for leftover in audio_dir.glob(f"{aid}.*"):
            try:
                leftover.unlink()
            except Exception:
                pass
    return jsonify(project=_editor_project_public(code, saved))


# --------------------------------------------------------------------------
# API: Roblox Studio capture sessions (real 3D frames recorded in Studio)
# --------------------------------------------------------------------------

STUDIO_TOKEN_HINT = "Link your Roblox Studio plugin first: Account → Studio plugin → Create link code."
STUDIO_LOCK = threading.RLock()


def _studio_dir(sid: str) -> Path:
    sid = str(sid or "")
    if not re.fullmatch(r"cap_[a-f0-9]{8,32}", sid):
        return STUDIO / "_invalid"
    return STUDIO / sid


def _load_session(sid: str) -> dict | None:
    path = _studio_dir(sid) / "session.json"
    with STUDIO_LOCK:
        if not path.exists():
            return None
        # Windows + OneDrive folders can briefly lock a file while another
        # thread or the sync client touches it, so retry the read.
        for attempt in range(6):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else None
            except (OSError, ValueError):
                if attempt == 5:
                    return None
                time.sleep(0.03)
    return None


def _save_session(sid: str, data: dict) -> None:
    """Atomically save a session, tolerating Windows/OneDrive file locks.

    Frame uploads arrive several times a second. On Windows os.replace() can
    fail with WinError 5 when the sync client or a reader touches the target,
    so the write is retried with unique temp names and finally falls back to
    rewriting the file in place instead of surfacing a 500 to the plugin.
    """
    folder = _studio_dir(sid)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "session.json"
    payload = json.dumps(data, indent=1)
    with STUDIO_LOCK:
        tmp = folder / f"session.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            tmp.write_text(payload, encoding="utf-8")
        except OSError:
            tmp = folder / f"session.{secrets.token_hex(4)}.tmp"
            tmp.write_text(payload, encoding="utf-8")
        last: OSError | None = None
        for attempt in range(14):
            try:
                os.replace(tmp, target)
                return
            except OSError as exc:
                last = exc
                time.sleep(0.02 + 0.02 * attempt)
        # Last resort: overwrite the target directly (never leaves the session
        # missing, which would make the plugin think the recording vanished).
        for attempt in range(10):
            try:
                target.write_text(payload, encoding="utf-8")
                break
            except OSError as exc:
                last = exc
                time.sleep(0.05)
        else:
            raise last or OSError("Could not save the Studio session.")
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _studio_plan_public(plan: dict, story: dict) -> dict:
    """Camera-ready shot list sent to the Studio plugin (no local file paths)."""
    cast = story.get("cast") or []
    lines = plan.get("lines") or story.get("lines") or []
    shots = []
    for shot in plan.get("shots") or []:
        idx = int(shot.get("index") or 0)
        line = lines[idx] if idx < len(lines) else {}
        direction = line.get("shot") or {}
        cast_names = []
        for cid in direction.get("cast") or []:
            if isinstance(cid, int) and 0 <= cid < len(cast):
                cast_names.append(cast[cid].get("name") or "")
            elif isinstance(cid, str):
                cast_names.append(cid)
        shots.append({
            "index": idx,
            "start": shot.get("start"),
            "duration": shot.get("duration"),
            "lineStart": shot.get("line_start"),
            "speech": shot.get("speech"),
            "text": line.get("text") or "",
            "speaker": line.get("speakerName") or line.get("speaker") or "",
            "kind": line.get("kind") or "narration",
            "setting": direction.get("setting") or "street",
            "shot": direction.get("shot") or "wide",
            "cast": cast_names,
            "focus": direction.get("focus") or 0,
            "prop": direction.get("prop"),
            "mood": direction.get("mood") or plan.get("mood") or "mystery",
        })
    return {
        "title": plan.get("title") or story.get("title") or "Untitled",
        "mood": plan.get("mood") or story.get("mood") or "mystery",
        "total": plan.get("total"),
        "intro": plan.get("intro"),
        "outro": plan.get("outro"),
        "bodyDuration": plan.get("body_duration"),
        "shots": shots,
        "cast": [{"name": c.get("name") or "Star", "role": c.get("role") or "kid",
                  "skin": c.get("skin") or "#F2C6A0", "shirt": c.get("shirt") or "#3E6BB5"}
                 for c in cast],
    }


def _studio_prepare(sid: str, story: dict, voice: str) -> None:
    sess = _load_session(sid)
    if not sess:
        return
    try:
        plan = render_mod.prepare(story, voice)
        folder = _studio_dir(sid)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (folder / "story.json").write_text(json.dumps(story), encoding="utf-8")
        sess = _load_session(sid) or sess
        sess["state"] = "ready"
        sess["plan"] = _studio_plan_public(plan, story)
        sess["total"] = plan.get("total")
        sess["bodyDuration"] = plan.get("body_duration")
        sess["prepareSeconds"] = round(time.time() - float(sess.get("createdAt") or time.time()), 1)
        _save_session(sid, sess)
    except Exception as exc:
        sess = _load_session(sid) or sess
        sess["state"] = "error"
        sess["error"] = str(exc)[:300]
        _save_session(sid, sess)


def _clean_studio(max_age: float = 86400.0) -> None:
    cutoff = time.time() - max_age
    for folder in STUDIO.iterdir() if STUDIO.exists() else []:
        try:
            if folder.is_dir() and folder.name.startswith("cap_") and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
        except Exception:
            pass


@app.post("/api/plugin/studio/start")
def api_studio_start():
    user = auth.plugin_user()
    if not user:
        return jsonify(error=STUDIO_TOKEN_HINT), 401
    data = json_body()
    story_key = data.get("storyId")
    row = db.get_story(story_key) if story_key else None
    if not row:
        return jsonify(error="That story expired. Write it again, then press Record in Studio."), 404
    if row["user_id"] not in (None, user["id"]):
        return jsonify(error="That story belongs to another account."), 403
    if not _rate_ok(f"studio:{user['id']}", 30, 3600):
        return jsonify(error="You've started a lot of Studio recordings. Try again in a bit."), 429
    story = row["payload"]
    voice = data.get("voice") or story.get("voice") or "adam-deeper"
    if voice not in voices.VOICE_MAP:
        voice = "adam-deeper"
    sid = "cap_" + secrets.token_hex(8)
    folder = _studio_dir(sid)
    (folder / "frames").mkdir(parents=True, exist_ok=True)
    sess = {
        "id": sid, "userId": user["id"], "storyId": story_key, "voice": voice,
        "title": story.get("title") or "Untitled", "state": "preparing",
        "fps": STUDIO_FPS, "width": STUDIO_W, "height": STUDIO_H,
        "frames": 0, "ext": "", "createdAt": time.time(),
    }
    _save_session(sid, sess)
    threading.Thread(target=_studio_prepare, args=(sid, story, voice), daemon=True,
                     name="studio-prepare").start()
    return jsonify(session=sid, state="preparing", fps=STUDIO_FPS, width=STUDIO_W, height=STUDIO_H)


@app.get("/api/plugin/studio/status/<sid>")
def api_studio_status(sid: str):
    user = auth.plugin_user()
    if not user:
        return jsonify(error=STUDIO_TOKEN_HINT), 401
    sess = _load_session(sid)
    if not sess or sess.get("userId") != user["id"]:
        return jsonify(error="That recording session was not found. Press Record again."), 404
    out = {
        "session": sid, "state": sess.get("state"), "fps": sess.get("fps"),
        "width": sess.get("width"), "height": sess.get("height"),
        "frames": sess.get("frames", 0), "frameExt": sess.get("ext") or "jpg",
        "jobId": sess.get("jobId"),
    }
    if sess.get("state") == "ready":
        out["plan"] = sess.get("plan")
    if sess.get("state") == "error":
        out["error"] = sess.get("error") or "Could not prepare this story."
    return jsonify(out)


@app.post("/api/plugin/studio/frame")
def api_studio_frame():
    user = auth.plugin_user()
    if not user:
        return jsonify(error=STUDIO_TOKEN_HINT), 401
    data = json_body()
    sid = str(data.get("session") or "")
    raw = str(data.get("data") or "")
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    if not raw:
        return jsonify(error="Frame data is missing."), 400
    if len(raw) > 5 * 1024 * 1024:
        return jsonify(error="That frame is too large. Keep capture frames under 4 MB."), 413
    try:
        blob = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return jsonify(error="Frame was not valid base64."), 400
    if len(blob) < 64 or len(blob) > 4 * 1024 * 1024:
        return jsonify(error="Frame is empty or too large."), 400
    try:
        idx = int(data.get("index"))
    except (TypeError, ValueError):
        return jsonify(error="Frame index is missing."), 400
    if idx < 0 or idx >= (int(STUDIO_FPS * 900) + 60):
        return jsonify(error="Frame index is out of range."), 400

    with STUDIO_LOCK:
        sess = _load_session(sid)
        if not sess or sess.get("userId") != user["id"]:
            return jsonify(error="Recording session not found. Press Record again."), 404
        if sess.get("state") != "ready":
            return jsonify(error="That recording session has already finished."), 409
        ext = (sess.get("ext") or "").lower()
        if not ext:
            ext = "png" if blob[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
        folder = _studio_dir(sid) / "frames"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"frame_{idx:05d}.{ext}"
        if dest.exists() and dest.stat().st_size > 500:
            received = len(list(folder.glob(f"frame_*.{ext}")))
            return jsonify(ok=True, index=idx, received=received, duplicate=True)
        try:
            import io

            from PIL import Image
            with Image.open(io.BytesIO(blob)) as im:
                rgb = im.convert("RGB")
                if rgb.width < 64 or rgb.height < 64 or rgb.width > 4096 or rgb.height > 4096:
                    return jsonify(error="Frame size is not supported."), 400
                if ext == "jpg":
                    rgb.save(dest, "JPEG", quality=88)
                else:
                    rgb.save(dest, "PNG")
        except Exception:
            try:
                dest.unlink(missing_ok=True)
            except Exception:
                pass
            return jsonify(error="That frame was not a readable image."), 400
        if not sess.get("ext"):
            sess["ext"] = ext
        received = len(list(folder.glob(f"frame_*.{ext}")))
        sess["frames"] = received
        _save_session(sid, sess)
    return jsonify(ok=True, index=idx, received=received)


@app.post("/api/plugin/studio/finish")
def api_studio_finish():
    user = auth.plugin_user()
    if not user:
        return jsonify(error=STUDIO_TOKEN_HINT), 401
    data = json_body()
    sid = str(data.get("session") or "")
    with STUDIO_LOCK:
        sess = _load_session(sid)
        if not sess or sess.get("userId") != user["id"]:
            return jsonify(error="That recording session was not found. Press Record again."), 404
        if sess.get("state") == "rendering" and sess.get("jobId"):
            return jsonify(job=db.job_public(db.get_job(sess["jobId"])), state="rendering")
        if sess.get("state") != "ready":
            return jsonify(error="That recording session is not ready yet."), 409
        folder = _studio_dir(sid) / "frames"
        ext = (sess.get("ext") or "").lower()
        received = len(list(folder.glob(f"frame_*.{ext}"))) if ext and folder.exists() else 0
        if received < 2:
            return jsonify(error="No Studio frames arrived. Record again and keep the Studio window in front."), 400
        try:
            plan = json.loads((_studio_dir(sid) / "plan.json").read_text(encoding="utf-8"))
            story = json.loads((_studio_dir(sid) / "story.json").read_text(encoding="utf-8"))
        except Exception:
            return jsonify(error="The prepared story is missing. Press Record again."), 410
        jid = "job_" + secrets.token_hex(8)
        code = new_code()
        db.create_job(jid, user["id"], sess.get("storyId") or "", sess.get("voice") or "adam-deeper",
                      0, 0, False, bool(data.get("fast")), kind="studio", source_code=sid, stage="Queued")
        db.update_job(jid, video_code=code,
                      meta=json.dumps({"story": story, "title": sess.get("title"), "code": code,
                                       "shots": len(plan.get("shots") or [])}))
        sess.update({"state": "rendering", "jobId": jid, "frames": received, "videoCode": code})
        _save_session(sid, sess)
        JOBS.put(jid)
    return jsonify(job=db.job_public(db.get_job(jid)), state="rendering")


@app.post("/api/plugin/studio/cancel")
def api_studio_cancel():
    user = auth.plugin_user()
    if not user:
        return jsonify(error=STUDIO_TOKEN_HINT), 401
    sid = str(json_body().get("session") or "")
    with STUDIO_LOCK:
        sess = _load_session(sid)
        if sess and sess.get("userId") == user["id"] and sess.get("state") != "rendering":
            shutil.rmtree(_studio_dir(sid), ignore_errors=True)
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Worker
# --------------------------------------------------------------------------

JOBS: queue.Queue[str] = queue.Queue()
_worker_started = False
_worker_lock = threading.Lock()


def _worker():
    while True:
        jid = JOBS.get()
        try:
            _run_job(jid)
        except Exception as exc:  # pragma: no cover
            print(f"[worker] {jid} crashed: {exc}")
            db.update_job(jid, status="error", stage="Failed", error=str(exc)[:400])
        finally:
            JOBS.task_done()


def _job_progress(jid: str):
    def progress(pct: float, stage: str):
        db.update_job(jid, progress=max(0.0, min(1.0, float(pct))), stage=str(stage)[:120])
    return progress


def _register_video(code: str, jid: str, uid: int, title: str, meta: dict, watermark: bool = False) -> dict:
    duration = float(meta.get("duration") or 0)
    db.add_video(code, jid, uid, title or "Untitled",
                 str(VIDEOS / code / "final.mp4"), "poster.jpg", duration,
                 int(meta.get("size") or 0), watermark)
    return db.video_public(db.get_video(code))


def _run_export_job(row) -> None:
    """Worker branch for editor exports (trim/split, subtitles, audio mix)."""
    jid = row["id"]
    code = row["source_code"]
    out_code = row["video_code"] or new_code()
    db.update_job(jid, status="rendering", stage="Preparing the edit", progress=0.01,
                  started_at=time.time(), video_code=out_code)
    progress = _job_progress(jid)
    try:
        project = editor.load_project(code) or editor.ensure_project(code) or {}
        project = editor.sanitize_project(code, project)
        editor.save_project(code, project)
        meta = editor.export(code, out_code, project, row["user_id"], jid, progress=progress,
                             fast=bool(row["fast"]))
        video = _register_video(out_code, jid, row["user_id"], project.get("title") or "Untitled", meta)
        payload = {"video": video, "shots": meta.get("shots", 0), "code": out_code,
                   "editOf": code, "title": project.get("title")}
        db.update_job(jid, status="done", stage="Ready", progress=1.0,
                      finished_at=time.time(), meta=json.dumps(payload))
    except Exception as exc:
        db.update_job(jid, status="error", stage="Failed", error=str(exc)[:400],
                      finished_at=time.time())
        print(f"[worker] export failed: {exc}")


def _run_studio_job(row) -> None:
    """Worker branch for real 3D frames recorded by the Roblox Studio plugin."""
    jid = row["id"]
    sid = row["source_code"]
    code = row["video_code"] or new_code()
    folder = _studio_dir(sid)
    db.update_job(jid, status="rendering", stage="Preparing Studio footage", progress=0.5,
                  started_at=time.time(), video_code=code)
    progress = _job_progress(jid)
    try:
        sess = _load_session(sid) or {}
        plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
        story = json.loads((folder / "story.json").read_text(encoding="utf-8"))
        frames_dir = folder / "frames"
        ext = (sess.get("ext") or "jpg").lower()
        fps = float(sess.get("fps") or STUDIO_FPS)
        received = len(list(frames_dir.glob(f"frame_*.{ext}")))
        meta = render_mod.render_from_frames(
            story, plan, sess.get("voice") or row["voice"], code, fps, frames_dir, ext, received,
            watermark=bool(row["watermark"]), progress=progress, fast=bool(row["fast"]))
        video = _register_video(code, jid, row["user_id"], story.get("title") or "Untitled", meta,
                                bool(row["watermark"]))
        payload = {"story": story, "video": video, "shots": meta.get("shots", 0), "code": code}
        db.update_job(jid, status="done", stage="Ready", progress=1.0,
                      finished_at=time.time(), meta=json.dumps(payload))
        sess["state"] = "done"
        _save_session(sid, sess)
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            # Windows/OneDrive can hold a directory handle for a moment.
            time.sleep(0.3)
            shutil.rmtree(folder, ignore_errors=True)
    except Exception as exc:
        db.update_job(jid, status="error", stage="Failed", error=str(exc)[:400],
                      finished_at=time.time())
        sess = _load_session(sid)
        if sess:
            sess["state"] = "failed"
            _save_session(sid, sess)
        print(f"[worker] studio render failed: {exc}")


def _run_job(jid: str) -> None:
    row = db.get_job(jid)
    if not row or row["status"] not in ("queued",):
        return
    kind = row["kind"] if "kind" in row.keys() and row["kind"] else "render"
    if kind == "export":
        _run_export_job(row)
        return
    if kind == "studio":
        _run_studio_job(row)
        return
    story_row = db.get_story(row["story_id"])
    if not story_row:
        db.update_job(jid, status="error", stage="Failed", error="Story missing")
        return
    story = story_row["payload"]
    code = row["video_code"] or new_code()
    db.update_job(jid, status="rendering", stage="Starting", progress=0.01, started_at=time.time(),
                  video_code=code)

    def progress(pct: float, stage: str):
        db.update_job(jid, progress=float(pct), stage=stage)

    try:
        meta = render_mod.render(story, row["voice"], code, watermark=bool(row["watermark"]),
                                 progress=progress, fast=bool(row["fast"]))
        duration = float(meta.get("duration") or 0)
        db.add_video(code, jid, row["user_id"], story.get("title", "Untitled"),
                     str(VIDEOS / code / "final.mp4"), "poster.jpg", duration,
                     int(meta.get("size") or 0), bool(row["watermark"]))
        video = db.video_public(db.get_video(code))
        meta_payload = {"story": story, "video": video, "shots": meta.get("shots", 0), "code": code}
        db.update_job(jid, status="done", stage="Ready", progress=1.0,
                      finished_at=time.time(), meta=json.dumps(meta_payload))
    except Exception as exc:
        # refund whatever was charged
        cost = int(row["credits_used"])
        used_free = int(row["used_free"])
        paid = max(0, cost - used_free)
        if used_free or paid:
            db.add_credits(row["user_id"], free=used_free, paid=paid,
                           reason="refund: failed render")
        db.update_job(jid, status="error", stage="Failed", error=str(exc)[:400],
                      finished_at=time.time())
        print(f"[worker] render failed: {exc}")


def start_workers(count: int = 1) -> None:
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        for _ in range(count):
            threading.Thread(target=_worker, daemon=True, name="subanimations-render").start()
        _worker_started = True


_clean_studio(43200)
start_workers(1)
threading.Thread(target=voices.warm_samples, daemon=True, name="voice-warmup").start()


if __name__ == "__main__":
    from .config import HOST, PORT

    app.run(host=HOST, port=PORT, debug=False, threaded=True, use_reloader=False)

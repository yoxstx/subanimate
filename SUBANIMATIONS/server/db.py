"""SQLite persistence for accounts, stories, renders, credits and payments."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterable

from .config import DB_PATH

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE,
  name TEXT NOT NULL DEFAULT '',
  pass_hash TEXT,
  created_at REAL NOT NULL,
  free_credits INTEGER NOT NULL DEFAULT 0,
  paid_credits INTEGER NOT NULL DEFAULT 0,
  plan TEXT NOT NULL DEFAULT 'free',
  plan_credits INTEGER NOT NULL DEFAULT 0,
  plan_renews_at REAL,
  last_free_grant REAL NOT NULL DEFAULT 0,
  free_used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS stories (
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  prompt TEXT NOT NULL,
  mode TEXT NOT NULL,
  genre TEXT NOT NULL,
  title TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  story_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  progress REAL NOT NULL DEFAULT 0,
  stage TEXT NOT NULL DEFAULT 'Queued',
  video_code TEXT,
  error TEXT,
  credits_used INTEGER NOT NULL DEFAULT 0,
  used_free INTEGER NOT NULL DEFAULT 0,
  voice TEXT NOT NULL DEFAULT 'adam-deeper',
  watermark INTEGER NOT NULL DEFAULT 0,
  meta TEXT,
  created_at REAL NOT NULL,
  started_at REAL,
  finished_at REAL
);
CREATE TABLE IF NOT EXISTS videos (
  code TEXT PRIMARY KEY,
  job_id TEXT,
  user_id INTEGER,
  title TEXT NOT NULL,
  path TEXT NOT NULL,
  poster TEXT,
  duration REAL NOT NULL DEFAULT 0,
  bytes INTEGER NOT NULL DEFAULT 0,
  watermark INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL,
  downloads INTEGER NOT NULL DEFAULT 0,
  expires_at REAL
);
CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  kind TEXT NOT NULL,
  item TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  credits INTEGER NOT NULL,
  status TEXT NOT NULL,
  receipt TEXT,
  card_last4 TEXT,
  creator_code TEXT,
  created_at REAL NOT NULL,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  delta_free INTEGER NOT NULL DEFAULT 0,
  delta_paid INTEGER NOT NULL DEFAULT 0,
  reason TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tts_cache (
  key TEXT PRIMARY KEY,
  path TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS plugin_links (
  code TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  token TEXT UNIQUE,
  created_at REAL NOT NULL,
  last_used REAL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  name TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_videos_user ON videos(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_stories_user ON stories(user_id, created_at DESC);
"""

# Columns added after the first release. Applied idempotently on startup.
MIGRATIONS = [
    ("jobs", "fast", "INTEGER NOT NULL DEFAULT 0"),
    ("videos", "fast", "INTEGER NOT NULL DEFAULT 0"),
    ("jobs", "kind", "TEXT NOT NULL DEFAULT 'render'"),
    ("jobs", "source_code", "TEXT"),
]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx() -> Iterable[sqlite3.Connection]:
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init() -> None:
    with tx() as conn:
        conn.executescript(SCHEMA)
        for table, column, decl in MIGRATIONS:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def q(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with tx() as conn:
        return conn.execute(sql, args).fetchall()


def q1(sql: str, args: tuple = ()) -> sqlite3.Row | None:
    rows = q(sql, args)
    return rows[0] if rows else None


def run(sql: str, args: tuple = ()) -> None:
    with tx() as conn:
        conn.execute(sql, args)


def now() -> float:
    return time.time()


# --- users -----------------------------------------------------------------

def create_user(email: str | None, name: str, pass_hash: str | None, free_credits: int) -> int:
    stamp = now()
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, name, pass_hash, created_at, free_credits, last_free_grant)"
            " VALUES (?,?,?,?,?,?)",
            (email.lower() if email else None, name, pass_hash, stamp, free_credits, stamp),
        )
        return int(cur.lastrowid)


def user_by_id(uid: int):
    return q1("SELECT * FROM users WHERE id=?", (uid,))


def user_by_email(email: str):
    return q1("SELECT * FROM users WHERE email=?", (email.lower(),))


def add_credits(uid: int, free: int = 0, paid: int = 0, reason: str = "") -> None:
    with tx() as conn:
        conn.execute(
            "UPDATE users SET free_credits = MAX(0, free_credits + ?),"
            " paid_credits = MAX(0, paid_credits + ?) WHERE id=?",
            (free, paid, uid),
        )
        conn.execute(
            "INSERT INTO ledger (user_id, delta_free, delta_paid, reason, created_at) VALUES (?,?,?,?,?)",
            (uid, free, paid, reason, now()),
        )


def spend_credits(uid: int, cost: int, reason: str) -> tuple[bool, int]:
    """Spend free credits first. Returns (ok, free_used)."""
    with _lock, tx() as conn:
        row = conn.execute("SELECT free_credits, paid_credits FROM users WHERE id=?", (uid,)).fetchone()
        if not row:
            return False, 0
        free, paid = int(row["free_credits"]), int(row["paid_credits"])
        if free + paid < cost:
            return False, 0
        use_free = min(free, cost)
        use_paid = cost - use_free
        conn.execute(
            "UPDATE users SET free_credits=?, paid_credits=?, free_used=free_used+? WHERE id=?",
            (free - use_free, paid - use_paid, use_free, uid),
        )
        conn.execute(
            "INSERT INTO ledger (user_id, delta_free, delta_paid, reason, created_at) VALUES (?,?,?,?,?)",
            (uid, -use_free, -use_paid, reason, now()),
        )
        return True, use_free


def grant_weekly_free(uid: int) -> int:
    """Give a free video credit once a week on the free plan. Returns credits granted."""
    from .config import FREE_REFILL_CREDITS, FREE_REFILL_DAYS

    with _lock, tx() as conn:
        row = conn.execute("SELECT plan, last_free_grant, free_credits FROM users WHERE id=?", (uid,)).fetchone()
        if not row or row["plan"] != "free":
            return 0
        if now() - float(row["last_free_grant"]) < FREE_REFILL_DAYS * 86400:
            return 0
        if int(row["free_credits"]) > 0:
            # Still has the free video; just move the window forward.
            conn.execute("UPDATE users SET last_free_grant=? WHERE id=?", (now(), uid))
            return 0
        conn.execute(
            "UPDATE users SET free_credits=free_credits+?, last_free_grant=? WHERE id=?",
            (FREE_REFILL_CREDITS, now(), uid),
        )
        conn.execute(
            "INSERT INTO ledger (user_id, delta_free, delta_paid, reason, created_at) VALUES (?,?,0,?,?)",
            (uid, FREE_REFILL_CREDITS, "weekly free video", now()),
        )
        return FREE_REFILL_CREDITS


def public_user(row) -> dict[str, Any]:
    if not row:
        return {}
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"] or (row["email"].split("@")[0] if row["email"] else "Guest"),
        "guest": not bool(row["email"]),
        "credits": int(row["free_credits"]) + int(row["paid_credits"]),
        "freeCredits": int(row["free_credits"]),
        "paidCredits": int(row["paid_credits"]),
        "plan": row["plan"],
        "planCredits": int(row["plan_credits"]),
        "planRenewsAt": row["plan_renews_at"],
        "freeUsed": int(row["free_used"]),
    }


# --- stories ---------------------------------------------------------------

def save_story(sid: str, uid: int | None, prompt: str, mode: str, genre: str, title: str, payload: dict) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO stories (id, user_id, prompt, mode, genre, title, payload, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (sid, uid, prompt, mode, genre, title, json.dumps(payload), now()),
        )


def get_story(sid: str):
    row = q1("SELECT * FROM stories WHERE id=?", (sid,))
    if row:
        row = dict(row)
        row["payload"] = json.loads(row["payload"])
    return row


def update_story(sid: str, genre: str, title: str, payload: dict) -> None:
    run("UPDATE stories SET genre=?, title=?, payload=? WHERE id=?",
        (genre, title, json.dumps(payload), sid))


# --- jobs ------------------------------------------------------------------

def create_job(jid: str, uid: int, story_id: str, voice: str, cost: int, used_free: int, watermark: bool,
               fast: bool = False, kind: str = "render", source_code: str | None = None,
               status: str = "queued", stage: str = "Queued") -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO jobs (id, user_id, story_id, status, progress, stage, credits_used, used_free,"
            " voice, watermark, fast, kind, source_code, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (jid, uid, story_id, status, 0, stage, cost, used_free, voice, int(watermark),
             int(fast), kind, source_code, now()),
        )


def update_job(jid: str, **fields) -> None:
    if not fields:
        return
    keys = ", ".join(f"{k}=?" for k in fields)
    with tx() as conn:
        conn.execute(f"UPDATE jobs SET {keys} WHERE id=?", (*fields.values(), jid))


def get_job(jid: str):
    return q1("SELECT * FROM jobs WHERE id=?", (jid,))


def fail_unfinished_jobs(reason: str = "The server restarted before this render finished.") -> int:
    """Mark queued/rendering jobs as failed and refund any credits they spent."""
    with tx() as conn:
        rows = conn.execute(
            "SELECT id, user_id, credits_used, used_free FROM jobs"
            " WHERE status IN ('queued', 'rendering', 'preparing', 'recording')"
        ).fetchall()
        for row in rows:
            cost = int(row["credits_used"] or 0)
            free_used = int(row["used_free"] or 0)
            paid_used = max(0, cost - free_used)
            if cost:
                conn.execute(
                    "UPDATE users SET free_credits = free_credits + ?,"
                    " paid_credits = paid_credits + ? WHERE id=?",
                    (free_used, paid_used, row["user_id"]),
                )
                conn.execute(
                    "INSERT INTO ledger (user_id, delta_free, delta_paid, reason, created_at)"
                    " VALUES (?,?,?,?,?)",
                    (row["user_id"], free_used, paid_used, "refund: interrupted render", now()),
                )
            conn.execute(
                "UPDATE jobs SET status='error', stage='Stopped', error=?, progress=0 WHERE id=?",
                (reason, row["id"]),
            )
    return len(rows)



def job_public(row) -> dict[str, Any]:
    if not row:
        return {}
    meta = json.loads(row["meta"]) if row["meta"] else {}
    keys = row.keys()
    return {
        "id": row["id"],
        "status": row["status"],
        "progress": round(float(row["progress"]), 3),
        "stage": row["stage"],
        "code": row["video_code"],
        "error": row["error"],
        "creditsUsed": row["credits_used"],
        "watermark": bool(row["watermark"]),
        "fast": bool(row["fast"]) if "fast" in keys else False,
        "voice": row["voice"],
        "createdAt": row["created_at"],
        "story": meta.get("story"),
        "video": meta.get("video"),
        "shots": meta.get("shots", 0),
        "kind": (row["kind"] if "kind" in keys and row["kind"] else "render"),
        "sourceCode": (row["source_code"] if "source_code" in keys else None),
        "editOf": meta.get("editOf"),
    }


# --- videos ----------------------------------------------------------------

def add_video(code: str, job_id: str, uid: int, title: str, path: str, poster: str, duration: float,
              size: int, watermark: bool) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO videos (code, job_id, user_id, title, path, poster, duration, bytes, watermark, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, job_id, uid, title, path, poster, duration, size, int(watermark), now()),
        )


def get_video(code: str):
    return q1("SELECT * FROM videos WHERE code=?", (code.upper(),))


def bump_download(code: str) -> None:
    run("UPDATE videos SET downloads=downloads+1 WHERE code=?", (code.upper(),))


def user_videos(uid: int, limit: int = 24) -> list:
    return q("SELECT * FROM videos WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (uid, limit))


def video_public(row) -> dict[str, Any]:
    if not row:
        return {}
    return {
        "code": row["code"],
        "title": row["title"],
        "duration": round(float(row["duration"]), 2),
        "bytes": row["bytes"],
        "watermark": bool(row["watermark"]),
        "createdAt": row["created_at"],
        "downloads": row["downloads"],
        "poster": f"/media/thumbs/{row['code']}.jpg" if row["poster"] else None,
        "src": f"/media/videos/{row['code']}.mp4",
        "page": f"/v/{row['code']}",
    }


# --- payments --------------------------------------------------------------

def add_payment(pid: str, uid: int, kind: str, item: str, cents: int, credits: int, status: str,
                receipt: str, last4: str, creator_code: str, meta: dict | None = None) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO payments (id, user_id, kind, item, amount_cents, credits, status, receipt,"
            " card_last4, creator_code, created_at, meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, uid, kind, item, cents, credits, status, receipt, last4, creator_code, now(),
             json.dumps(meta or {})),
        )


def user_payments(uid: int, limit: int = 12) -> list:
    return q("SELECT * FROM payments WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (uid, limit))


def has_purchases(uid: int) -> bool:
    """True once an account has bought any pack or plan (removes the watermark)."""
    row = q1("SELECT 1 AS ok FROM payments WHERE user_id=? AND status='paid' LIMIT 1", (uid,))
    return bool(row)


def renew_plan_if_due(uid: int) -> int:
    """Roll a monthly plan forward when its renewal time has passed."""
    with _lock, tx() as conn:
        row = conn.execute(
            "SELECT plan, plan_credits, plan_renews_at FROM users WHERE id=?", (uid,)
        ).fetchone()
        if not row or row["plan"] == "free" or not row["plan_renews_at"]:
            return 0
        now_ts = now()
        if now_ts < float(row["plan_renews_at"]):
            return 0
        credits = int(row["plan_credits"] or 0)
        if credits <= 0:
            return 0
        periods = int((now_ts - float(row["plan_renews_at"])) // (30 * 86400)) + 1
        grant = credits * periods
        next_at = float(row["plan_renews_at"]) + periods * 30 * 86400
        conn.execute(
            "UPDATE users SET paid_credits=paid_credits+?, plan_renews_at=? WHERE id=?",
            (grant, next_at, uid),
        )
        conn.execute(
            "INSERT INTO ledger (user_id, delta_free, delta_paid, reason, created_at)"
            " VALUES (?,0,?,?,?)",
            (uid, grant, "monthly plan renewal", now_ts),
        )
        return grant


def payment_public(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "item": row["item"],
        "amount": round(row["amount_cents"] / 100, 2),
        "credits": row["credits"],
        "status": row["status"],
        "receipt": row["receipt"],
        "last4": row["card_last4"],
        "createdAt": row["created_at"],
    }


# --- studio plugin links ---------------------------------------------------

def create_plugin_code(code: str, uid: int) -> None:
    run("INSERT OR REPLACE INTO plugin_links (code, user_id, token, created_at, last_used)"
        " VALUES (?,?,NULL,?,NULL)", (code, uid, now()))


def plugin_code_owner(code: str):
    return q1("SELECT * FROM plugin_links WHERE code=?", (code.upper(),))


def attach_plugin_token(code: str, token: str) -> None:
    run("UPDATE plugin_links SET token=?, last_used=? WHERE code=?", (token, now(), code.upper()))


def link_by_token(token: str):
    return q1("SELECT * FROM plugin_links WHERE token=?", (token,))


def touch_plugin_link(token: str) -> None:
    run("UPDATE plugin_links SET last_used=? WHERE token=?", (now(), token))


def user_link(uid: int):
    return q1("SELECT * FROM plugin_links WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (uid,))


def delete_link(uid: int) -> None:
    run("DELETE FROM plugin_links WHERE user_id=?", (uid,))


def consume_plugin_code(code: str) -> None:
    """Make a one-time link code unusable once a token is issued."""
    run("UPDATE plugin_links SET code=? WHERE code=?", ("USED" + secrets_token(), code.upper()))


def secrets_token() -> str:
    import secrets

    return secrets.token_hex(5).upper()


# --- contact messages ------------------------------------------------------

def add_message(uid: int | None, name: str, email: str, subject: str, body: str) -> None:
    run("INSERT INTO messages (user_id, name, email, subject, body, created_at) VALUES (?,?,?,?,?,?)",
        (uid, name[:120], email[:200], subject[:160], body[:4000], now()))


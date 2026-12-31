"""Accounts, password hashing, email validation and session helpers."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from flask import g, session

from . import db

ITERATIONS = 240_000

# Practical, strict email pattern: dot-atom local part + at least one domain
# label + an alphabetic TLD. The full checks below add length, label and
# disposable-domain rules on top of this.
EMAIL_RE = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$"
)

# Throwaway inbox domains people use to get around sign-up forms.
DISPOSABLE_DOMAINS = {
    "10minutemail.com", "10minutemail.net", "20minutemail.com", "33mail.com",
    "burnermail.io", "dispostable.com", "emailondeck.com", "fakeinbox.com",
    "getairmail.com", "getnada.com", "grr.la", "guerrillamail.biz", "guerrillamail.com",
    "guerrillamail.de", "guerrillamail.info", "guerrillamail.net", "guerrillamail.org",
    "guerrillamailblock.com", "harakirimail.com", "inboxbear.com", "mailcatch.com",
    "maildrop.cc", "mailinator.com", "mailnesia.com", "mintemail.com", "moakt.com",
    "mohmal.com", "pokemail.net", "sharklasers.com", "spam4.me", "temp-mail.io",
    "temp-mail.org", "tempail.com", "tempmail.com", "tempmail.net", "tempmailo.com",
    "tempr.email", "throwawaymail.com", "trashmail.com", "yopmail.com", "yopmail.fr",
    "yopmail.net", "emailfake.com", "fakemail.net", "mailsac.com", "mail.tm",
}

# Common misspellings of popular providers. We don't reject them outright — we
# tell the person what they probably meant so they can fix it before signing up.
DOMAIN_TYPOS = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com",
    "gmail.co": "gmail.com", "gmail.con": "gmail.com", "gmail.cm": "gmail.com",
    "gmail.om": "gmail.com", "gmaill.com": "gmail.com", "gnail.com": "gmail.com",
    "gmailcom": "gmail.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com",
    "yahoo.co": "yahoo.com", "yahoo.con": "yahoo.com", "yhaoo.com": "yahoo.com",
    "hotmial.com": "hotmail.com", "hotmai.com": "hotmail.com", "hotmal.com": "hotmail.com",
    "hotmail.co": "hotmail.com", "hotmail.con": "hotmail.com", "outlok.com": "outlook.com",
    "outloo.com": "outlook.com", "outlook.co": "outlook.com", "outlook.con": "outlook.com",
    "iclod.com": "icloud.com", "icloud.co": "icloud.com", "icloud.con": "icloud.com",
    "protonmai.com": "protonmail.com", "proton.me.con": "proton.me",
}

# Domains that exist but never receive mail. Signing up with these means the
# person can never recover their account, so we block them too.
NO_MAIL_DOMAINS = {"example.com", "example.org", "example.net", "localhost", "test.com"}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2${ITERATIONS}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        _, iters, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


def current_user():
    if "user" in g:
        return g.user
    user = _token_user()
    if user is None:
        uid = session.get("uid")
        user = db.user_by_id(uid) if uid else None
        if user:
            db.grant_weekly_free(user["id"])
            db.renew_plan_if_due(user["id"])
            user = db.user_by_id(uid)
    g.user = user
    return user


def _token_user():
    """Resolve a Roblox Studio plugin request from its bearer token."""
    try:
        from flask import request
    except Exception:  # pragma: no cover
        return None
    token = (request.headers.get("X-SUBANIMATIONS-Token")
             or request.headers.get("X-RoShot-Token") or "").strip()
    if not token:
        header = request.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    if not token:
        return None
    row = db.link_by_token(token)
    if not row:
        return None
    db.touch_plugin_link(token)
    return db.user_by_id(row["user_id"])


def plugin_user():
    """User behind a Roblox Studio plugin bearer token, or None.

    Studio plugin routes only accept the revocable link token; a website
    session cookie never authenticates them.
    """
    user = _token_user()
    if user:
        g.user = user
    return user


def require_user():
    user = current_user()
    if not user:
        raise PermissionError("Sign in first")
    return user


def login(user_id: int) -> None:
    session.clear()
    session["uid"] = int(user_id)
    session.permanent = True
    g.pop("user", None)


def logout() -> None:
    session.clear()
    g.pop("user", None)


def ensure_guest() -> int:
    """Create a cookie-backed guest account with the free video credits."""
    from .config import FREE_CREDITS

    uid = db.create_user(None, "Guest", None, FREE_CREDITS)
    login(uid)
    return uid


# ---------------------------------------------------------------------------
# Email + password validation
# ---------------------------------------------------------------------------

def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def email_problem(email: str) -> str | None:
    """Return a human-readable problem with an email address, or None if valid.

    This checks syntax strictly, rejects throwaway inboxes and addresses that
    can never receive mail. It cannot prove an inbox exists without sending a
    verification message, which this self-hosted app does not do.
    """
    email = normalize_email(email)
    if not email:
        return "Enter your email address."
    if len(email) > 254:
        return "That email address is too long."
    if any(ch.isspace() for ch in email):
        return "Email addresses cannot contain spaces."
    if email.count("@") != 1:
        return "Enter one email address, like name@gmail.com."
    local, _, domain = email.rpartition("@")
    if not local:
        return "Add the part before the @ in your email."
    if not domain:
        return "Add the part after the @ in your email."
    if len(local) > 64:
        return "The part before the @ is too long."
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return "The dots in your email are in the wrong place."
    if domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return "The domain in your email is not valid."
    if domain.startswith("www."):
        domain = domain[4:]
        return f"Remove \"www.\" — did you mean {local}@{domain}?"
    if not EMAIL_RE.match(email):
        return "That does not look like a real email address. Check for typos, like name@gmail.com."
    tld = domain.rsplit(".", 1)[-1]
    if len(tld) < 2 or not tld.isalpha():
        return "The ending of that email domain is not valid."
    if domain in NO_MAIL_DOMAINS or domain.endswith(".example") or domain.endswith(".invalid"):
        return "Use a real email address you can receive mail at."
    if domain in DISPOSABLE_DOMAINS:
        return "Disposable inboxes aren't accepted. Use a permanent email address."
    return None


def email_valid(email: str) -> bool:
    return email_problem(email) is None


def email_suggestion(email: str | None) -> str:
    """Suggest a corrected address for a common domain typo, or ''."""
    email = normalize_email(email)
    if "@" not in email:
        return ""
    local, _, domain = email.rpartition("@")
    fixed = DOMAIN_TYPOS.get(domain)
    if fixed and local:
        return f"{local}@{fixed}"
    return ""


def password_problem(password: str, *, email: str = "") -> str | None:
    password = password or ""
    if not password:
        return "Choose a password."
    if len(password) < 8:
        return "Use at least 8 characters for the password."
    if len(password) > 128:
        return "That password is too long — keep it under 128 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Mix at least one letter and one number into your password."
    if password.lower() in {"password1", "password123", "12345678a", "qwerty123", "abc12345", "letmein1"}:
        return "That password is too easy to guess. Pick something less common."
    local = normalize_email(email).rpartition("@")[0]
    if local and len(local) >= 4 and password.lower() == local:
        return "Don't use your email name as your password."
    return None


def password_score(password: str) -> int:
    """0-4 strength score used by the sign-up meter."""
    password = password or ""
    score = 0
    if len(password) >= 8:
        score += 1
    if len(password) >= 12:
        score += 1
    if re.search(r"[A-Z]", password) and re.search(r"[a-z]", password):
        score += 1
    if re.search(r"\d", password) and re.search(r"[^A-Za-z0-9]", password):
        score += 1
    return min(4, score)


def new_receipt() -> str:
    return "RS-" + time.strftime("%y%m%d") + "-" + secrets.token_hex(3).upper()

"""Passwords, sessions and role permissions. All checks run on the server."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db import SessionToken, User

ROLES = ("admin", "supervisor", "agent", "viewer")
ROLE_LABELS = {"admin": "Admin", "supervisor": "Supervisor", "agent": "Agent", "viewer": "Viewer"}

PERMISSIONS: dict[str, tuple[str, ...]] = {
    "view": ROLES,
    "simulator.use": ("admin", "supervisor", "agent"),
    "calls.take_over_live": ("admin", "supervisor"),
    "handover.handle": ("admin", "supervisor", "agent"),
    "tickets.update": ("admin", "supervisor", "agent"),
    "promises.reconcile": ("admin", "supervisor"),
    "lines.edit": ("admin", "supervisor"),
    "training.edit": ("admin", "supervisor"),
    "training.datasets": ("admin",),
    "rules.edit": ("admin",),
    "team.manage": ("admin",),
    "integrations.manage": ("admin",),
    "settings.edit": ("admin",),
}


def can(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, ())


def roles_for(permission: str) -> list[str]:
    return [ROLE_LABELS[r] for r in PERMISSIONS.get(permission, ())]


def permissions_for(role: str) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)


# --- passwords -------------------------------------------------------------------

def _iterations() -> int:
    # Tests lower this to stay fast; each hash records its own count.
    return max(1_000, int(os.environ.get("TUMI_PBKDF2_ITERATIONS", "240000")))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    iterations = _iterations()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
    return hmac.compare_digest(digest.hex(), digest_hex)


_DUMMY_HASH: str | None = None


def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so timing doesn't reveal unknown emails."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    verify_password(password, _DUMMY_HASH)


def password_problem(password: str) -> str | None:
    if len(password) < 10:
        return "Use at least 10 characters."
    return None


# --- sessions --------------------------------------------------------------------

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, hours: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.add(SessionToken(token_hash=_hash_token(token), user_id=user.id, created_at=now,
                        expires_at=now + timedelta(hours=hours)))
    user.last_login_at = now
    db.commit()
    return token


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    row = db.get(SessionToken, _hash_token(token))
    if row is None:
        return None
    if row.expires_at <= datetime.now(timezone.utc):
        db.delete(row)
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.active:
        return None
    return user


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
        db.commit()


def end_all_sessions(db: Session, user_id: str) -> None:
    db.execute(delete(SessionToken).where(SessionToken.user_id == user_id))


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


class LoginLimiter:
    """Slows down password guessing: 8 attempts per email per 5 minutes."""

    def __init__(self, attempts: int = 8, window_s: int = 300):
        self.attempts = attempts
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > self.window_s:
            hits.popleft()
        if len(hits) >= self.attempts:
            return False
        hits.append(now)
        return True

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)

"""Retell AI adapter: request signatures and message shapes.

Retell signs every webhook and custom-function request with the account's
API key. The header is `X-Retell-Signature: v=<ms timestamp>,d=<hex digest>`,
where the digest is HMAC-SHA256 of the raw request body followed by the
timestamp. This mirrors `retell.lib.webhook_auth` in Retell's Python SDK, so
no extra package is needed. Verify against the raw body, never re-serialised
JSON.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Any

MAX_SKEW_MS = 5 * 60 * 1000
_SIG_RE = re.compile(r"v=(\d+),d=([0-9a-f]{64})")

END_REASONS = {
    "user_hangup": "Caller hung up",
    "agent_hangup": "Agent ended the call",
    "call_transfer": "Transferred to staff",
    "voicemail_reached": "Reached voicemail",
    "inactivity": "Caller went silent",
    "max_duration_reached": "Call reached the maximum length",
}


def sign(raw_body: str, api_key: str, timestamp_ms: int | None = None) -> str:
    ts = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
    digest = hmac.new(api_key.encode(), (raw_body + str(ts)).encode(), hashlib.sha256).hexdigest()
    return f"v={ts},d={digest}"


def verify(raw_body: str, api_key: str, signature: str | None, now_ms: int | None = None) -> bool:
    if not api_key or not signature:
        return False
    m = _SIG_RE.fullmatch(signature.strip())
    if not m:
        return False
    ts = int(m.group(1))
    now = int(time.time() * 1000) if now_ms is None else now_ms
    if abs(now - ts) > MAX_SKEW_MS:
        return False
    expected = hmac.new(api_key.encode(), (raw_body + str(ts)).encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, m.group(2))


def end_reason(disconnection_reason: str | None) -> str:
    if not disconnection_reason:
        return "Call ended"
    return END_REASONS.get(disconnection_reason, disconnection_reason.replace("_", " ").capitalize())


def transcript_items(call: dict[str, Any]) -> list[tuple[str, str]]:
    """(speaker, text) pairs from Retell's transcript_object, skipping empty lines."""
    out: list[tuple[str, str]] = []
    for item in call.get("transcript_object") or []:
        if not isinstance(item, dict):
            continue
        role, content = item.get("role"), str(item.get("content") or "").strip()
        if role in ("agent", "user") and content:
            out.append(("agent" if role == "agent" else "caller", content))
    return out

"""Redacted audit log.

Every gateway decision is written here: operation, allowed or denied, the
reason, and redacted details. Nothing that identifies a customer (phone
numbers, full account numbers, names, unlock codes) is stored in clear.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

_PHONE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")
_CODE_RE = re.compile(r"\b\d{4}-\d{4}-\d{4}\b")
_ACCOUNT_RE = re.compile(r"\b\d{6}\b")

SENSITIVE_KEYS = {"phone", "caller_phone", "name", "first_name", "code", "unlock_code", "token", "password", "secret"}


def mask_account(account_no: str | None) -> str | None:
    if not account_no:
        return account_no
    return "•••" + account_no[-3:]


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return phone
    digits = re.sub(r"\D", "", phone)
    return "+" + digits[:3] + "•" * max(0, len(digits) - 5) + digits[-2:]


def redact_text(text: str) -> str:
    """Mask codes, phone numbers and account numbers inside free text."""
    text = _CODE_RE.sub("••••-••••-••••", text)
    text = _PHONE_RE.sub(lambda m: mask_phone(m.group(0)) or "", text)
    text = _ACCOUNT_RE.sub(lambda m: mask_account(m.group(0)) or "", text)
    return text


def redact(details: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in details.items():
        if key in SENSITIVE_KEYS:
            if key in ("phone", "caller_phone"):
                out[key] = mask_phone(str(value)) if value else value
            else:
                out[key] = "[redacted]" if value else value
        elif key in ("account_no", "account"):
            out[key] = mask_account(str(value)) if value else value
        elif isinstance(value, str):
            out[key] = redact_text(value)
        elif isinstance(value, dict):
            out[key] = redact(value)
        else:
            out[key] = value
    return out


@dataclass
class AuditEntry:
    op: str
    allowed: bool
    reason: str
    details: dict[str, Any]
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class AuditLog:
    def __init__(self, sink: Callable[[AuditEntry], None] | None = None):
        self.entries: list[AuditEntry] = []
        self._sink = sink

    def record(self, op: str, allowed: bool, reason: str, details: dict[str, Any] | None = None) -> AuditEntry:
        entry = AuditEntry(op=op, allowed=allowed, reason=redact_text(reason), details=redact(details or {}))
        self.entries.append(entry)
        if self._sink is not None:
            self._sink(entry)
        return entry

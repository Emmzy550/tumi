"""The solar company's system of record.

`CRM` is the interface Tumi talks to (always through the permission gateway).
`MockCRM` is a clearly labelled stand-in with a handful of made-up demo
accounts, so the product runs end to end without a real integration. Its
state can be exported and restored so mock payments survive restarts.
"""

from __future__ import annotations

import copy
import random
import secrets
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol


@dataclass(frozen=True)
class Account:
    account_no: str
    name: str
    phone: str
    balance: float
    paid_until: date
    product: str

    @property
    def first_name(self) -> str:
        return self.name.split()[0]

    @property
    def paid_up(self) -> bool:
        return self.balance <= 0


@dataclass(frozen=True)
class Payment:
    ref: str
    account_no: str
    amount: float
    provider: str
    paid_on: date
    matched: bool


class CRMError(Exception):
    pass


class NotConnected(CRMError):
    """Raised by adapters that need credentials the server does not have."""


class CRM(Protocol):
    is_mock: bool

    def get_account(self, account_no: str) -> Account | None: ...
    def pending_payments(self, account_no: str) -> list[Payment]: ...
    def payments_between(self, account_no: str, start: date, end: date) -> list[Payment]: ...
    def statement_through(self) -> date: ...
    def issue_unlock_code(self, account_no: str) -> str: ...
    def record_promise(self, account_no: str, amount: float, due: date) -> str: ...
    def open_payment_check(self, account_no: str, payment_ref: str | None) -> str: ...
    def log_fault(self, account_no: str, description: str) -> str: ...


def _demo_accounts(today: date) -> list[dict[str, Any]]:
    # Made-up people and numbers. Shown only in Mock mode, labelled "Mock data".
    return [
        dict(account_no="100234", name="Mwila Banda", phone="+260971000234", balance=0,
             paid_until=today + timedelta(days=12), product="Home 40 kit"),
        dict(account_no="100517", name="Chanda Mulenga", phone="+260966000517", balance=180,
             paid_until=today - timedelta(days=2), product="Home 80 kit with TV"),
        dict(account_no="100842", name="Thandiwe Phiri", phone="+260977000842", balance=95,
             paid_until=today + timedelta(days=3), product="Home 40 kit"),
        dict(account_no="101106", name="Lubasi Mwanza", phone="+260955001106", balance=240,
             paid_until=today - timedelta(days=6), product="Business 120 kit"),
        dict(account_no="101359", name="Choongo Hamweemba", phone="+260971001359", balance=0,
             paid_until=today + timedelta(days=25), product="Home 80 kit"),
    ]


class MockCRM:
    """In-memory stand-in for the solar company's system. Mock data only."""

    is_mock = True

    def __init__(self, today: date | None = None, state: dict[str, Any] | None = None, seed: int | None = None):
        self._today_override = today
        self._rng = random.Random(seed) if seed is not None else random.SystemRandom()
        if state:
            self._state = copy.deepcopy(state)
        else:
            t = self.today()
            self._state = {
                "accounts": {a["account_no"]: {**a, "paid_until": a["paid_until"].isoformat()} for a in _demo_accounts(t)},
                "payments": [
                    dict(ref="AM-58213907", account_no="100517", amount=180, provider="Airtel Money",
                         paid_on=(t - timedelta(days=1)).isoformat(), matched=False),
                    dict(ref="MM-11902277", account_no="100842", amount=100, provider="MTN MoMo",
                         paid_on=(t - timedelta(days=20)).isoformat(), matched=True),
                ],
                "promises": [],
                "checks": [],
                "faults": [],
                "codes": [],
            }

    # --- helpers -------------------------------------------------------------
    def today(self) -> date:
        return self._today_override or date.today()

    def export_state(self) -> dict[str, Any]:
        return copy.deepcopy(self._state)

    def _account(self, account_no: str) -> dict[str, Any] | None:
        return self._state["accounts"].get(account_no)

    def _ref(self, prefix: str) -> str:
        return f"{prefix}-{self._rng.randrange(16**6):06X}"

    # --- reads ---------------------------------------------------------------
    def list_accounts(self) -> list[Account]:
        return [self.get_account(no) for no in sorted(self._state["accounts"])]  # type: ignore[misc]

    def get_account(self, account_no: str) -> Account | None:
        raw = self._account(account_no)
        if raw is None:
            return None
        return Account(
            account_no=raw["account_no"], name=raw["name"], phone=raw["phone"],
            balance=float(raw["balance"]), paid_until=date.fromisoformat(raw["paid_until"]),
            product=raw["product"],
        )

    def _payments(self) -> list[Payment]:
        return [
            Payment(ref=p["ref"], account_no=p["account_no"], amount=float(p["amount"]),
                    provider=p["provider"], paid_on=date.fromisoformat(p["paid_on"]), matched=p["matched"])
            for p in self._state["payments"]
        ]

    def pending_payments(self, account_no: str) -> list[Payment]:
        return [p for p in self._payments() if p.account_no == account_no and not p.matched]

    def payments_between(self, account_no: str, start: date, end: date) -> list[Payment]:
        return [
            p for p in self._payments()
            if p.account_no == account_no and p.matched and start <= p.paid_on <= end
        ]

    def statement_through(self) -> date:
        """The last day for which the payment records are complete."""
        return self.today()

    # --- writes --------------------------------------------------------------
    def issue_unlock_code(self, account_no: str) -> str:
        acct = self.get_account(account_no)
        if acct is None or not acct.paid_up:
            raise CRMError("Account is not paid up")
        code = "-".join(f"{self._rng.randrange(10000):04d}" for _ in range(3))
        self._state["codes"].append({"account_no": account_no, "issued_on": self.today().isoformat()})
        return code

    def record_promise(self, account_no: str, amount: float, due: date) -> str:
        ref = self._ref("CRM-P")
        self._state["promises"].append(
            {"ref": ref, "account_no": account_no, "amount": amount, "due": due.isoformat()}
        )
        return ref

    def open_payment_check(self, account_no: str, payment_ref: str | None) -> str:
        ref = self._ref("CRM-C")
        self._state["checks"].append({"ref": ref, "account_no": account_no, "payment_ref": payment_ref})
        return ref

    def log_fault(self, account_no: str, description: str) -> str:
        ref = self._ref("CRM-F")
        self._state["faults"].append({"ref": ref, "account_no": account_no, "description": description})
        return ref

    # --- mock-only tools (used by the simulator in Mock mode) ----------------
    def add_payment(self, account_no: str, amount: float, provider: str = "Airtel Money",
                    paid_on: date | None = None, matched: bool = True) -> Payment:
        if self._account(account_no) is None:
            raise CRMError("Unknown account")
        ref = f"MOCK-{secrets.token_hex(4).upper()}"
        paid = paid_on or self.today()
        self._state["payments"].append(dict(
            ref=ref, account_no=account_no, amount=amount, provider=provider,
            paid_on=paid.isoformat(), matched=matched,
        ))
        if matched:
            raw = self._state["accounts"][account_no]
            raw["balance"] = max(0.0, float(raw["balance"]) - amount)
        return Payment(ref, account_no, float(amount), provider, paid, matched)


class HttpCRM:
    """Adapter for a real company system. Needs TUMI_CRM_URL and TUMI_CRM_TOKEN."""

    is_mock = False

    def __init__(self, base_url: str | None, token: str | None):
        if not base_url or not token:
            raise NotConnected("Set TUMI_CRM_URL and TUMI_CRM_TOKEN on the server.")
        self.base_url = base_url.rstrip("/")
        self._token = token

    def __getattr__(self, name: str):  # pragma: no cover - integration surface
        raise NotConnected(f"The company-system integration for {name!r} is not built for this provider yet.")

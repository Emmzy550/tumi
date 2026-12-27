"""The permission gateway: the only route from the agent to customer data.

Every operation checks the caller's verification state and the company's
rules, calls the company system only if allowed, and writes a redacted
audit entry either way. The dialogue never touches the CRM directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .audit import AuditLog, mask_account
from .crm import CRM, CRMError


@dataclass(frozen=True)
class Policy:
    promise_window_days: int = 7
    min_part_payment: float = 50.0
    max_promises_per_call: int = 1
    max_unlocks_per_call: int = 1
    max_payment_checks_per_call: int = 1
    # Fixed by Tumi: codes are only ever given to paid-up accounts.
    unlock_only_when_paid_up: bool = True
    low_confidence_threshold: float = 0.6

    def validate(self) -> list[str]:
        errors = []
        if not 1 <= self.promise_window_days <= 60:
            errors.append("Promise window must be between 1 and 60 days.")
        if self.min_part_payment < 0:
            errors.append("Minimum part-payment must be 0 or more.")
        for name in ("max_promises_per_call", "max_unlocks_per_call", "max_payment_checks_per_call"):
            if not 0 <= getattr(self, name) <= 5:
                errors.append(f"{name.replace('_', ' ').capitalize()} must be between 0 and 5.")
        if not self.unlock_only_when_paid_up:
            errors.append("Unlock only when paid up cannot be turned off.")
        if not 0.3 <= self.low_confidence_threshold <= 0.95:
            errors.append("Low-confidence threshold must be between 0.3 and 0.95.")
        return errors


@dataclass
class Decision:
    op: str
    allowed: bool
    reason: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class CallContext:
    caller_phone: str | None
    verified_account: str | None = None
    promises: int = 0
    unlocks: int = 0
    payment_checks: int = 0


class PermissionGateway:
    def __init__(self, crm: CRM, policy: Policy, audit: AuditLog, ctx: CallContext, today: date | None = None):
        self._crm = crm
        self.policy = policy
        self.audit = audit
        self.ctx = ctx
        self._today = today

    def today(self) -> date:
        return self._today or date.today()

    # --- internals -----------------------------------------------------------
    def _decide(self, op: str, allowed: bool, reason: str, details: dict[str, Any] | None = None,
                data: dict[str, Any] | None = None) -> Decision:
        self.audit.record(op, allowed, reason, details)
        return Decision(op, allowed, reason, data or {})

    def _require_verified(self, op: str, details: dict[str, Any] | None = None) -> Decision | None:
        if self.ctx.verified_account is None:
            return self._decide(op, False, "Caller not verified yet.", details)
        return None

    # --- operations ----------------------------------------------------------
    def verify_caller(self, account_no: str) -> Decision:
        op = "verify_caller"
        details = {"account_no": account_no, "caller_phone": self.ctx.caller_phone}
        account = self._crm.get_account(account_no)
        if account is None:
            return self._decide(op, False, "No account with that number.", details)
        if not self.ctx.caller_phone or _digits(account.phone) != _digits(self.ctx.caller_phone):
            return self._decide(op, False, "Caller's phone number does not match the account.", details)
        self.ctx.verified_account = account.account_no
        return self._decide(op, True, "Account number matched the caller's phone number.", details,
                            {"first_name": account.first_name, "account_ref": mask_account(account.account_no)})

    def get_account_summary(self) -> Decision:
        op = "get_account_summary"
        if (denied := self._require_verified(op)) is not None:
            return denied
        account = self._crm.get_account(self.ctx.verified_account)  # type: ignore[arg-type]
        assert account is not None
        return self._decide(op, True, "Caller verified; read-only lookup.", {"account_no": account.account_no},
                            {"balance": account.balance, "paid_until": account.paid_until, "paid_up": account.paid_up})

    def find_pending_payment(self) -> Decision:
        op = "find_pending_payment"
        if (denied := self._require_verified(op)) is not None:
            return denied
        pending = self._crm.pending_payments(self.ctx.verified_account)  # type: ignore[arg-type]
        if not pending:
            return self._decide(op, True, "Caller verified; no pending mobile money payment found.",
                                {"account_no": self.ctx.verified_account}, {"payment": None})
        p = max(pending, key=lambda x: x.paid_on)
        return self._decide(op, True, "Caller verified; pending mobile money payment found.",
                            {"account_no": self.ctx.verified_account, "payment_ref": p.ref},
                            {"payment": {"ref": p.ref, "amount": p.amount, "provider": p.provider, "date": p.paid_on}})

    def open_payment_check(self, payment_ref: str | None) -> Decision:
        op = "open_payment_check"
        details = {"account_no": self.ctx.verified_account, "payment_ref": payment_ref}
        if (denied := self._require_verified(op, details)) is not None:
            return denied
        limit = self.policy.max_payment_checks_per_call
        if self.ctx.payment_checks >= limit:
            return self._decide(op, False, f"Limit of {limit} payment check(s) per call reached.", details)
        crm_ref = self._crm.open_payment_check(self.ctx.verified_account, payment_ref)  # type: ignore[arg-type]
        self.ctx.payment_checks += 1
        return self._decide(op, True, "Caller verified; within the per-call limit.", {**details, "crm_ref": crm_ref},
                            {"crm_ref": crm_ref, "payment_ref": payment_ref})

    def _promise_terms(self, amount: float | None, due: date | None) -> tuple[bool, str, dict[str, Any]]:
        """The rule check itself: (allowed, reason, data). Requires a verified caller."""
        limit = self.policy.max_promises_per_call
        if self.ctx.promises >= limit:
            return False, f"Limit of {limit} promise(s) per call reached.", {"problem": "limit"}
        account = self._crm.get_account(self.ctx.verified_account)  # type: ignore[arg-type]
        assert account is not None
        if amount is not None:
            min_amount = min(self.policy.min_part_payment, account.balance) if account.balance > 0 else self.policy.min_part_payment
            if amount < min_amount:
                return False, f"Amount below the minimum part-payment of K{min_amount:g}.", {"problem": "amount", "min_amount": min_amount}
        if due is not None:
            last = self.today() + timedelta(days=self.policy.promise_window_days)
            if due < self.today() or due > last:
                return False, f"Date outside the {self.policy.promise_window_days}-day promise window.", {"problem": "date", "last_day": last}
        return True, "Within company rules.", {}

    def check_promise_terms(self, amount: float | None, due: date | None) -> Decision:
        """Validate a promise against the rules before it is read back. Saves nothing."""
        op = "check_promise_terms"
        details = {"amount": amount, "due": due.isoformat() if due else None}
        if (denied := self._require_verified(op, details)) is not None:
            return denied
        allowed, reason, data = self._promise_terms(amount, due)
        return self._decide(op, allowed, reason, details, data)

    def record_promise(self, amount: float, due: date, read_back_confirmed: bool) -> Decision:
        op = "record_promise"
        details = {"account_no": self.ctx.verified_account, "amount": amount, "due": due.isoformat()}
        if (denied := self._require_verified(op, details)) is not None:
            return denied
        if not read_back_confirmed:
            return self._decide(op, False, "Amount and date were not read back and confirmed by the caller.", details)
        # Re-check the rules at save time; the outcome is audited once, as record_promise.
        allowed, reason, _ = self._promise_terms(amount, due)
        if not allowed:
            return self._decide(op, False, reason, details)
        crm_ref = self._crm.record_promise(self.ctx.verified_account, amount, due)  # type: ignore[arg-type]
        self.ctx.promises += 1
        return self._decide(op, True, "Caller confirmed the read-back; within company rules.",
                            {**details, "crm_ref": crm_ref},
                            {"crm_ref": crm_ref, "amount": amount, "due": due,
                             "account_no": self.ctx.verified_account})

    def issue_unlock_code(self) -> Decision:
        op = "issue_unlock_code"
        if (denied := self._require_verified(op)) is not None:
            return denied
        details = {"account_no": self.ctx.verified_account}
        limit = self.policy.max_unlocks_per_call
        if self.ctx.unlocks >= limit:
            return self._decide(op, False, f"Limit of {limit} unlock code(s) per call reached.", details, {"problem": "limit"})
        account = self._crm.get_account(self.ctx.verified_account)  # type: ignore[arg-type]
        assert account is not None
        if not account.paid_up:
            return self._decide(op, False, "Account not paid up. Rule: unlock only when paid up.", details,
                                {"problem": "not_paid", "balance": account.balance})
        try:
            code = self._crm.issue_unlock_code(account.account_no)
        except CRMError as exc:
            return self._decide(op, False, f"Company system refused: {exc}", details, {"problem": "crm"})
        self.ctx.unlocks += 1
        return self._decide(op, True, "Account paid up; within the per-call limit.", details, {"code": code})

    def log_fault(self, description: str) -> Decision:
        op = "log_fault"
        details = {"account_no": self.ctx.verified_account, "description": description}
        if (denied := self._require_verified(op, details)) is not None:
            return denied
        crm_ref = self._crm.log_fault(self.ctx.verified_account, description)  # type: ignore[arg-type]
        return self._decide(op, True, "Caller verified; fault confirmed by the caller.", {**details, "crm_ref": crm_ref},
                            {"crm_ref": crm_ref, "account_no": self.ctx.verified_account})

    def request_handover(self, reason: str) -> Decision:
        return self._decide("request_handover", True, reason, {"account_no": self.ctx.verified_account})


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())[-9:]

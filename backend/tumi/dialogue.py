"""The call flow.

A small state machine. It decides what to say from the caller's words, but
every customer fact it states (name, balance, dates, codes, payments) comes
from a gateway decision. Promises are read back and confirmed before the
gateway is asked to save them. Two misunderstandings in a row, a request for
a person, or anything the agent is unsure of hands the call to staff.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .audit import redact_text
from .gateway import PermissionGateway
from .nlu import Understanding, detect_language_strict, understand
from .prompts import LineBook

# Steps of the call flow, in the order staff usually see them.
STEPS = {
    "greeting": "Greeting",
    "verify": "Verifying caller",
    "menu": "Listening for request",
    "account": "Explaining account",
    "promise_amount": "Promise: amount",
    "promise_date": "Promise: date",
    "promise_confirm": "Promise: read-back",
    "offer_promise": "Offering a promise",
    "payment_check": "Checking payment",
    "unlock": "Unlock code",
    "fault": "Fault: description",
    "fault_confirm": "Fault: read-back",
    "handover": "Handed to staff",
    "closing": "Closing",
}

# The flow as a diagram: nodes on a grid (col, row) and labelled edges.
FLOW_NODES = [
    {"id": "greeting", "col": 0, "row": 0},
    {"id": "verify", "col": 0, "row": 1},
    {"id": "menu", "col": 0, "row": 2},
    {"id": "account", "col": -2, "row": 3},
    {"id": "payment_check", "col": -1, "row": 3},
    {"id": "unlock", "col": 0, "row": 3},
    {"id": "promise_amount", "col": 1, "row": 3},
    {"id": "fault", "col": 2, "row": 3},
    {"id": "offer_promise", "col": 0, "row": 4},
    {"id": "promise_date", "col": 1, "row": 4},
    {"id": "fault_confirm", "col": 2, "row": 4},
    {"id": "promise_confirm", "col": 1, "row": 5},
    {"id": "handover", "col": -2, "row": 2},
    {"id": "closing", "col": 0, "row": 6},
]
FLOW_EDGES = [
    ("greeting", "verify", "Account number"),
    ("verify", "menu", "Verified by gateway"),
    ("verify", "handover", "2 failed attempts"),
    ("menu", "account", "Balance"),
    ("menu", "payment_check", "Reported payment"),
    ("menu", "unlock", "Unlock code"),
    ("menu", "promise_amount", "Promise to pay"),
    ("menu", "fault", "Fault"),
    ("menu", "handover", "Asks for a person / 2 misunderstandings"),
    ("unlock", "offer_promise", "Not paid up"),
    ("offer_promise", "promise_amount", "Yes"),
    ("promise_amount", "promise_date", "Amount within rules"),
    ("promise_date", "promise_confirm", "Date within window"),
    ("promise_confirm", "menu", "Yes: saved"),
    ("promise_confirm", "promise_amount", "No: start again"),
    ("fault", "fault_confirm", "Description"),
    ("fault_confirm", "menu", "Yes: logged"),
    ("account", "menu", "Anything else"),
    ("payment_check", "menu", "Check opened"),
    ("menu", "closing", "Goodbye"),
]


@dataclass
class AgentLine:
    key: str
    lang: str
    text: str            # spoken by text-to-speech; may contain an unlock code
    gloss: str | None
    review_status: str | None
    display_text: str    # stored and shown to staff; codes masked
    display_gloss: str | None


@dataclass
class Event:
    kind: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class TurnResult:
    lines: list[AgentLine]
    step: str
    events: list[Event]
    ended: bool = False
    handed_over: bool = False
    caller_language: str | None = None


class Dialogue:
    def __init__(self, gateway: PermissionGateway, lines: LineBook, company_name: str, today: date | None = None):
        self.gw = gateway
        self.lines = lines
        self.company = company_name
        self._today = today
        self.step = "greeting"
        self.misunderstandings = 0
        self.language_votes: Counter[str] = Counter()
        self.ended = False
        self.handed_over = False
        self.pending_intent: Understanding | None = None
        self.promise_amount: float | None = None
        self.promise_date: date | None = None
        self.fault_summary: str | None = None
        self.actions: Counter[str] = Counter()
        self._out: list[AgentLine] = []
        self._events: list[Event] = []

    # --- public --------------------------------------------------------------
    def today(self) -> date:
        return self._today or self.gw.today()

    @property
    def language(self) -> str:
        if not self.language_votes:
            return "ny"
        return self.language_votes.most_common(1)[0][0]

    def reply_language(self) -> str:
        lang = self.language
        if lang in ("ny", "en"):
            return lang
        return lang if self.lines.has_language(lang) else "ny"

    def start(self) -> TurnResult:
        self._say("greeting", company=self.company)
        self.step = "verify"
        return self._flush()

    def handle(self, text: str, confidence: float | None = None) -> TurnResult:
        if self.ended or self.handed_over:
            return self._flush()
        text = text.strip()
        if not text:
            return self._misunderstood(heard=False)
        if confidence is not None and confidence < self.gw.policy.low_confidence_threshold:
            return self._misunderstood(heard=False)

        u = understand(text, self.today())
        # Only turns with real evidence vote: "mmm" or digits say nothing about language.
        if (heard_lang := detect_language_strict(text)) is not None:
            self.language_votes[heard_lang] += 1

        if u.has("human"):
            self._handover("Caller asked for a person.")
            return self._flush()

        handler = getattr(self, f"_on_{self.step}", None)
        if handler is None:
            return self._misunderstood()
        handler(u)
        return self._flush()

    # --- step handlers -------------------------------------------------------
    def _on_verify(self, u: Understanding) -> None:
        if u.account_number is None:
            if u.intent and u.intent not in ("yes", "no", "greeting"):
                self.pending_intent = u
            self._miss(retry_key="verify_retry")
            return
        if u.intent and u.intent not in ("yes", "no", "greeting"):
            self.pending_intent = u
        decision = self.gw.verify_caller(u.account_number)
        if not decision.allowed:
            self._miss(retry_key="verify_failed")
            return
        self._understood()
        self._events.append(Event("verified", {"account_ref": decision.data["account_ref"]}))
        if self.pending_intent is not None:
            pending, self.pending_intent = self.pending_intent, None
            self.step = "menu"
            self._route(pending)
        else:
            self._say("verified", first_name=decision.data["first_name"])
            self.step = "menu"

    def _on_menu(self, u: Understanding) -> None:
        self._route(u)

    def _route(self, u: Understanding) -> None:
        intent = next((i for i in u.intents if i not in ("greeting",)), None)
        if intent == "payment_reported":
            self._understood()
            self._payment_check()
        elif intent == "promise":
            self._understood()
            self._start_promise(u)
        elif intent == "unlock":
            self._understood()
            self._unlock()
        elif intent == "fault":
            self._understood()
            self._start_fault(u)
        elif intent == "account":
            self._understood()
            self._account()
        elif intent == "yes":
            self._understood()
            self._say("menu_prompt")
        elif intent in ("no", "goodbye"):
            self._understood()
            self._goodbye()
        else:
            self._miss()

    def _on_offer_promise(self, u: Understanding) -> None:
        if u.has("yes") or u.has("promise"):
            self._understood()
            self._start_promise(u)
        elif u.has("no") or u.has("goodbye"):
            self._understood()
            self._say("offer_promise_declined")
            self.step = "menu"
        else:
            self._route_or_miss(u, retry_key="unlock_not_paid", retry_slots=self._balance_slots())

    def _on_promise_amount(self, u: Understanding) -> None:
        if u.amount is None:
            self._miss(retry_key="promise_ask_amount")
            return
        self._understood()
        if u.date is not None and self.promise_date is None:
            self.promise_date = u.date
        self._set_amount(u.amount)

    def _on_promise_date(self, u: Understanding) -> None:
        if u.date is None:
            self._miss(retry_key="promise_ask_date", retry_slots={"window": self.gw.policy.promise_window_days})
            return
        self._understood()
        self._set_date(u.date)

    def _on_promise_confirm(self, u: Understanding) -> None:
        if u.has("yes") and not u.has("no"):
            self._understood()
            decision = self.gw.record_promise(self.promise_amount or 0, self.promise_date or self.today(),
                                              read_back_confirmed=True)
            if decision.allowed:
                self.actions["promise"] += 1
                self._events.append(Event("promise_recorded", {
                    "amount": decision.data["amount"], "due": decision.data["due"],
                    "crm_ref": decision.data["crm_ref"], "account_no": decision.data["account_no"],
                }))
                self._say("promise_saved", amount=decision.data["amount"], date=decision.data["due"],
                          ref=decision.data["crm_ref"])
                self._say("anything_else")
                self.promise_amount = self.promise_date = None
                self.step = "menu"
            else:
                self._handover(f"Promise could not be saved: {decision.reason}")
            return
        if u.has("no"):
            self._understood()
            # "No, 200 on Friday" corrects the terms rather than starting over.
            if u.amount is not None or u.date is not None:
                if u.date is not None:
                    self.promise_date = u.date
                if u.amount is not None:
                    self._set_amount(u.amount)
                else:
                    self._set_date(self.promise_date)  # type: ignore[arg-type]
                return
            self.promise_amount = self.promise_date = None
            self._say("promise_restart")
            self.step = "promise_amount"
            return
        self._miss(retry_key="promise_read_back",
                   retry_slots={"amount": self.promise_amount, "date": self.promise_date})

    def _on_fault(self, u: Understanding) -> None:
        if len(u.text.split()) < 2:
            self._miss(retry_key="fault_ask")
            return
        self._understood()
        self.fault_summary = u.text.strip()
        self._say("fault_read_back", summary=self.fault_summary)
        self.step = "fault_confirm"

    def _on_fault_confirm(self, u: Understanding) -> None:
        if u.has("yes") and not u.has("no"):
            self._understood()
            decision = self.gw.log_fault(self.fault_summary or "")
            if not decision.allowed:
                self._handover(f"Fault could not be logged: {decision.reason}")
                return
            self.actions["fault"] += 1
            self._events.append(Event("fault_logged", {
                "description": self.fault_summary, "crm_ref": decision.data["crm_ref"],
                "account_no": decision.data["account_no"],
            }))
            self._say("fault_logged", ref=decision.data["crm_ref"])
            self._say("anything_else")
            self.fault_summary = None
            self.step = "menu"
        elif u.has("no"):
            self._understood()
            self.fault_summary = None
            self._say("fault_ask")
            self.step = "fault"
        else:
            self._miss(retry_key="fault_read_back", retry_slots={"summary": self.fault_summary})

    # --- actions -------------------------------------------------------------
    def _account(self) -> None:
        self.step = "account"
        d = self.gw.get_account_summary()
        if not d.allowed:
            self._handover(f"Unsure: {d.reason}")
            return
        self.actions["account"] += 1
        self._events.append(Event("account_explained"))
        if d.data["paid_up"]:
            self._say("account_paid_up", paid_until=d.data["paid_until"])
        else:
            self._say("account_owing", balance=d.data["balance"], paid_until=d.data["paid_until"])
        self._say("anything_else")
        self.step = "menu"

    def _payment_check(self) -> None:
        self.step = "payment_check"
        found = self.gw.find_pending_payment()
        if not found.allowed:
            self._handover(f"Unsure: {found.reason}")
            return
        payment = found.data.get("payment")
        opened = self.gw.open_payment_check(payment["ref"] if payment else None)
        if not opened.allowed:
            self._say("payment_check_not_allowed")
            self._say("anything_else")
            self.step = "menu"
            return
        self.actions["payment_check"] += 1
        self._events.append(Event("payment_check_opened", {
            "crm_ref": opened.data["crm_ref"], "payment": payment,
            "account_no": self.gw.ctx.verified_account,
        }))
        if payment:
            self._say("payment_check_found", amount=payment["amount"], provider=payment["provider"],
                      date=payment["date"], ref=opened.data["crm_ref"])
        else:
            self._say("payment_check_none", ref=opened.data["crm_ref"])
        self._say("anything_else")
        self.step = "menu"

    def _unlock(self) -> None:
        self.step = "unlock"
        d = self.gw.issue_unlock_code()
        if d.allowed:
            self.actions["unlock"] += 1
            self._events.append(Event("unlock_issued"))
            self._say("unlock_code", code=d.data["code"])
            self._say("anything_else")
            self.step = "menu"
            return
        problem = d.data.get("problem")
        if problem == "not_paid":
            self._say("unlock_not_paid", balance=d.data["balance"])
            self.step = "offer_promise"
        elif problem == "limit":
            self._say("unlock_not_allowed")
            self._say("anything_else")
            self.step = "menu"
        else:
            self._handover(f"Unsure: {d.reason}")

    def _start_promise(self, u: Understanding) -> None:
        terms = self.gw.check_promise_terms(None, None)
        if not terms.allowed:
            if terms.data.get("problem") == "limit":
                self._say("promise_not_allowed")
                self._say("anything_else")
                self.step = "menu"
            else:
                self._handover(f"Unsure: {terms.reason}")
            return
        self.promise_amount = None
        # "Ndilibe ndalama lero" (no money today) is not a promise for today.
        self.promise_date = u.date if u.date and u.date != self.today() else None
        if u.amount is not None and u.has("promise"):
            self._set_amount(u.amount)
        else:
            self._say("promise_ask_amount")
            self.step = "promise_amount"

    def _set_amount(self, amount: float) -> None:
        terms = self.gw.check_promise_terms(amount, None)
        if not terms.allowed:
            if terms.data.get("problem") == "amount":
                self._say("promise_amount_too_low", min_amount=terms.data["min_amount"])
                self.step = "promise_amount"
            else:
                self._handover(f"Unsure: {terms.reason}")
            return
        self.promise_amount = amount
        if self.promise_date is not None:
            self._set_date(self.promise_date)
        else:
            self._say("promise_ask_date", window=self.gw.policy.promise_window_days)
            self.step = "promise_date"

    def _set_date(self, due: date) -> None:
        terms = self.gw.check_promise_terms(self.promise_amount, due)
        if not terms.allowed:
            if terms.data.get("problem") == "date":
                self.promise_date = None
                self._say("promise_date_invalid", window=self.gw.policy.promise_window_days,
                          last_day=terms.data["last_day"])
                self.step = "promise_date"
            else:
                self._handover(f"Unsure: {terms.reason}")
            return
        self.promise_date = due
        self._say("promise_read_back", amount=self.promise_amount, date=due)
        self.step = "promise_confirm"

    def _start_fault(self, u: Understanding) -> None:
        # If the caller already described the fault, read it back straight away.
        if len(u.text.split()) >= 5:
            self.fault_summary = u.text.strip()
            self._say("fault_read_back", summary=self.fault_summary)
            self.step = "fault_confirm"
        else:
            self._say("fault_ask")
            self.step = "fault"

    def _goodbye(self) -> None:
        self._say("goodbye", company=self.company)
        self.step = "closing"
        self.ended = True
        self._events.append(Event("call_ended", {"by": "agent"}))

    def _handover(self, reason: str) -> None:
        self.gw.request_handover(reason)
        self._say("handover")
        self.step = "handover"
        self.handed_over = True
        self._events.append(Event("handover", {"reason": reason}))

    # --- misunderstanding handling -------------------------------------------
    def _understood(self) -> None:
        self.misunderstandings = 0

    def _miss(self, retry_key: str = "not_understood", retry_slots: dict[str, Any] | None = None) -> None:
        self.misunderstandings += 1
        if self.misunderstandings >= 2:
            reason = "Two misunderstandings in a row."
            if self.step == "verify":
                reason = "Caller could not be verified after two attempts."
            self._handover(reason)
            return
        self._say(retry_key, **(retry_slots or {}))

    def _route_or_miss(self, u: Understanding, retry_key: str, retry_slots: dict[str, Any]) -> None:
        if any(i in u.intents for i in ("payment_reported", "unlock", "fault", "account")):
            self.step = "menu"
            self._route(u)
        else:
            self._miss(retry_key=retry_key, retry_slots=retry_slots)

    def _misunderstood(self, heard: bool = True) -> TurnResult:
        self._miss(retry_key="not_understood" if heard else "not_heard")
        return self._flush()

    def _balance_slots(self) -> dict[str, Any]:
        d = self.gw.get_account_summary()
        return {"balance": d.data.get("balance", 0)} if d.allowed else {"balance": 0}

    # --- output --------------------------------------------------------------
    def _say(self, key: str, **slots: Any) -> None:
        r = self.lines.render(key, self.reply_language(), slots)
        self._out.append(AgentLine(
            key=key, lang=r.lang, text=r.text, gloss=r.gloss, review_status=r.review_status,
            display_text=_mask_codes(r.text), display_gloss=_mask_codes(r.gloss) if r.gloss else None,
        ))

    def _flush(self) -> TurnResult:
        out, events = self._out, self._events
        self._out, self._events = [], []
        return TurnResult(lines=out, step=self.step, events=events, ended=self.ended,
                          handed_over=self.handed_over, caller_language=self.language if self.language_votes else None)


def _mask_codes(text: str) -> str:
    # Unlock codes are spoken to the caller but never stored in clear.
    import re
    return re.sub(r"\b\d{4}-\d{4}-\d{4}\b", "••••-••••-••••", text)


__all__ = ["Dialogue", "TurnResult", "AgentLine", "Event", "STEPS", "FLOW_NODES", "FLOW_EDGES", "redact_text"]

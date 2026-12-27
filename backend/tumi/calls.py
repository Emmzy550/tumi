"""Runs calls and stores everything that happens on them.

One `CallManager` per server. Each running call keeps its dialogue in
memory; every turn, gateway decision, promise, ticket and handover is
written to the database and published to the company's live channel.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, attributes

from . import nlu
from .audit import AuditEntry, AuditLog, mask_account, mask_phone
from .config import Settings
from .crm import CRM, HttpCRM, MockCRM
from .db import AuditEvent, Call, Company, LineOverrideRow, PromiseToPay, RuleSet, Ticket, Turn, User, short_id, utcnow
from .dialogue import Dialogue, TurnResult
from .gateway import CallContext, PermissionGateway, Policy
from .hub import Hub
from .prompts import LineBook, LineOverride
from .serialize import audit_dict, call_summary, promise_dict, ticket_dict, turn_dict
from .session import CallSession

LUSAKA = ZoneInfo("Africa/Lusaka")

INTENT_WORDS = {
    "payment_reported": "a payment they made", "promise": "paying later", "unlock": "an unlock code",
    "fault": "a fault", "account": "their balance", "human": "speaking to a person",
}


def lusaka_today() -> date:
    return datetime.now(LUSAKA).date()


class CallNotRunning(Exception):
    pass


class CallStateError(Exception):
    pass


@dataclass
class CallRuntime:
    call_id: str
    company_id: str
    dialogue: Dialogue
    pending_audit: list[AuditEntry] = field(default_factory=list)
    session: CallSession | None = None
    caller_intents: list[str] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)
    # what the agent last said, unmasked, for text-to-speech on phone calls
    last_spoken: list = field(default_factory=list)


def get_rules(db: Session, company_id: str) -> RuleSet:
    rules = db.get(RuleSet, company_id)
    if rules is None:
        rules = RuleSet(company_id=company_id)
        db.add(rules)
        db.flush()
    return rules


def policy_from(rules: RuleSet) -> Policy:
    return Policy(
        promise_window_days=rules.promise_window_days,
        min_part_payment=rules.min_part_payment,
        max_promises_per_call=rules.max_promises_per_call,
        max_unlocks_per_call=rules.max_unlocks_per_call,
        max_payment_checks_per_call=rules.max_payment_checks_per_call,
        low_confidence_threshold=rules.low_confidence_threshold,
    )


def line_book(db: Session, company_id: str) -> LineBook:
    rows = db.scalars(select(LineOverrideRow).where(LineOverrideRow.company_id == company_id)).all()
    return LineBook({(r.key, r.lang): LineOverride(r.key, r.lang, r.text, r.status) for r in rows})


def record_audit(db: Session, company_id: str, *, kind: str, op: str, summary: str, actor: User | None = None,
                 actor_name: str | None = None, call_id: str | None = None, allowed: bool | None = None,
                 details: dict[str, Any] | None = None, actor_type: str | None = None) -> AuditEvent:
    ev = AuditEvent(
        company_id=company_id, kind=kind, op=op, summary=summary, call_id=call_id, allowed=allowed,
        actor_type=actor_type or ("user" if actor else "system"),
        actor_id=actor.id if actor else None,
        actor_name=actor.name if actor else (actor_name or "System"),
        details=details or {},
    )
    db.add(ev)
    return ev


class CallManager:
    def __init__(self, settings: Settings, hub: Hub):
        self.settings = settings
        self.hub = hub
        self.runtimes: dict[str, CallRuntime] = {}
        self._crms: dict[str, CRM] = {}
        self._lock = threading.RLock()

    # --- company system ----------------------------------------------------------
    def crm_for(self, db: Session, company: Company) -> CRM:
        with self._lock:
            crm = self._crms.get(company.id)
            if crm is not None:
                return crm
            if self.settings.is_mock or not self.settings.crm_url:
                mock = MockCRM(state=company.mock_crm_state)
                if company.mock_crm_state is None:
                    company.mock_crm_state = mock.export_state()
                crm = mock
            else:
                crm = HttpCRM(self.settings.crm_url, self.settings.crm_token)
            self._crms[company.id] = crm
            return crm

    def save_crm(self, company: Company) -> None:
        crm = self._crms.get(company.id)
        if isinstance(crm, MockCRM):
            company.mock_crm_state = crm.export_state()
            attributes.flag_modified(company, "mock_crm_state")

    def forget_crm(self, company_id: str) -> None:
        with self._lock:
            self._crms.pop(company_id, None)

    # --- lifecycle ---------------------------------------------------------------
    def start_call(self, db: Session, company: Company, *, channel: str, caller_phone: str | None,
                   twilio_call_sid: str | None = None) -> tuple[Call, CallRuntime]:
        crm = self.crm_for(db, company)
        call = Call(
            id=short_id(db, Call, "CALL"), company_id=company.id, channel=channel,
            is_mock=self.settings.is_mock or channel == "simulator" or getattr(crm, "is_mock", True),
            status="active", step="greeting", language="ny", caller_ref=mask_phone(caller_phone),
            twilio_call_sid=twilio_call_sid, started_at=utcnow(),
        )
        db.add(call)
        db.flush()
        runtime_holder: dict[str, CallRuntime] = {}
        audit = AuditLog(sink=lambda e: runtime_holder["rt"].pending_audit.append(e))
        rules = get_rules(db, company.id)
        gw = PermissionGateway(crm, policy_from(rules), audit, CallContext(caller_phone=caller_phone),
                               today=lusaka_today())
        dialogue = Dialogue(gw, line_book(db, company.id), company.name)
        rt = CallRuntime(call.id, company.id, dialogue)
        runtime_holder["rt"] = rt
        with self._lock:
            self.runtimes[call.id] = rt
        result = dialogue.start()
        self.apply_result(db, company, call, rt, result)
        record_audit(db, company.id, kind="call", op="call_started", call_id=call.id, actor_type="agent",
                     actor_name="Tumi", summary=f"Call started ({'simulator' if channel == 'simulator' else 'phone'}).")
        db.commit()
        self.hub.publish(company.id, {"type": "call.started", "call": call_summary(call)})
        return call, rt

    def runtime(self, call_id: str) -> CallRuntime:
        rt = self.runtimes.get(call_id)
        if rt is None:
            raise CallNotRunning(call_id)
        return rt

    def caller_turn(self, db: Session, company: Company, call: Call, text: str, *,
                    confidence: float | None, typed: bool, lang: str | None = None,
                    answer: bool = True) -> list[Turn]:
        if call.status == "ended":
            raise CallStateError("This call has ended.")
        rt = self.runtime(call.id)
        with rt.lock:
            u = nlu.understand(text, lusaka_today())
            rt.caller_intents.extend(i for i in u.intents if i in INTENT_WORDS)
            turn = self._add_turn(db, call, speaker="caller", lang=lang or u.language, text=text,
                                  confidence=confidence, typed=typed, step=call.step)
            new_turns = [turn]
            if call.status == "active" and answer:
                result = rt.dialogue.handle(text, confidence)
                new_turns += self.apply_result(db, company, call, rt, result)
            db.commit()
        self._publish_turns(company.id, call, new_turns)
        return new_turns

    def staff_turn(self, db: Session, company: Company, call: Call, user: User, text: str) -> Turn:
        if call.status != "with_staff" or call.taken_over_by != user.id:
            raise CallStateError("Take over the call before replying.")
        turn = self._add_turn(db, call, speaker="staff", lang=nlu.detect_language(text), text=text,
                              confidence=None, typed=True, step=call.step, staff_name=user.name)
        db.commit()
        self._publish_turns(company.id, call, [turn])
        return turn

    def take_over(self, db: Session, company: Company, call: Call, user: User) -> Call:
        if call.status == "ended":
            raise CallStateError("This call has ended.")
        if call.status == "with_staff":
            raise CallStateError("Someone has already taken over this call.")
        rt = self.runtimes.get(call.id)
        was = call.status
        call.status = "with_staff"
        call.taken_over_by = user.id
        call.taken_over_at = utcnow()
        if call.handover_at is None:
            call.handover_at = call.taken_over_at
            call.handover_reason = f"Taken over by {user.name} while Tumi was handling it."
            call.handover_summary = self._summary(db, call, rt)
        if rt is not None:
            rt.dialogue.handed_over = True
            if rt.session is not None:
                rt.session.paused = True
        call.step = "handover"
        record_audit(db, company.id, kind="call", op="take_over", call_id=call.id, actor=user,
                     summary=f"{user.name} took over the call" + (" from the handover queue." if was == "waiting_for_staff" else " while it was live."))
        db.commit()
        self.hub.publish(company.id, {"type": "call.updated", "call": call_summary(call, user.name)})
        return call

    def end_call(self, db: Session, company: Company, call: Call, *, reason: str, actor: User | None = None) -> Call:
        if call.status == "ended":
            return call
        rt = self.runtimes.pop(call.id, None)
        call.outcome = self._outcome(call, rt, reason)
        call.status = "ended"
        call.ended_at = utcnow()
        call.end_reason = reason
        record_audit(db, company.id, kind="call", op="call_ended", call_id=call.id, actor=actor,
                     actor_name=None if actor else "Tumi", actor_type=None if actor else "agent",
                     summary=f"Call ended: {reason}. Outcome: {call.outcome.replace('_', ' ')}.")
        db.commit()
        self.hub.publish(company.id, {"type": "call.updated", "call": call_summary(call)})
        return call

    def interrupt_orphans(self, db: Session) -> int:
        """Calls left open by a restart cannot continue; record that honestly."""
        open_calls = db.scalars(select(Call).where(Call.status != "ended")).all()
        for call in open_calls:
            if call.id in self.runtimes:
                continue
            call.status = "ended"
            call.ended_at = utcnow()
            call.end_reason = "Server restarted during the call"
            call.outcome = "handed_over" if call.handover_at else "dropped"
            record_audit(db, call.company_id, kind="call", op="call_ended", call_id=call.id,
                         summary="Call ended because the server restarted.")
        db.commit()
        return len(open_calls)

    # --- applying dialogue results ----------------------------------------------
    def apply_result(self, db: Session, company: Company, call: Call, rt: CallRuntime, result: TurnResult) -> list[Turn]:
        rt.last_spoken = list(result.lines)
        turns = [
            self._add_turn(db, call, speaker="agent", lang=line.lang, text=line.display_text, gloss=line.display_gloss,
                           confidence=None, typed=False, step=result.step, line_key=line.key,
                           review_status=line.review_status)
            for line in result.lines
        ]
        for entry in rt.pending_audit:
            ev = record_audit(db, company.id, kind="gateway", op=entry.op, call_id=call.id, allowed=entry.allowed,
                              actor_type="agent", actor_name="Tumi", summary=entry.reason, details=entry.details)
            ev.at = entry.at
            db.flush()
            self.hub.publish(company.id, {"type": "call.gateway", "call_id": call.id, "decision": audit_dict(ev)})
        rt.pending_audit.clear()

        call.step = result.step
        if result.caller_language:
            call.language = result.caller_language
        call.misunderstandings = rt.dialogue.misunderstandings
        ended = False
        for ev in result.events:
            if ev.kind == "verified":
                call.account_no = rt.dialogue.gw.ctx.verified_account
            elif ev.kind == "promise_recorded":
                p = PromiseToPay(
                    id=short_id(db, PromiseToPay, "PRM"), company_id=company.id, call_id=call.id,
                    account_no=ev.data["account_no"], amount=float(ev.data["amount"]), due_date=ev.data["due"],
                    crm_ref=ev.data["crm_ref"], status="upcoming", is_mock=call.is_mock,
                )
                db.add(p)
                db.flush()
                self.hub.publish(company.id, {"type": "promise.created", "promise": promise_dict(p)})
            elif ev.kind in ("payment_check_opened", "fault_logged"):
                if ev.kind == "fault_logged":
                    kind, summary = "fault", ev.data["description"]
                else:
                    kind = "payment_check"
                    pay = ev.data.get("payment")
                    summary = (
                        f"Caller reported a payment. Pending {pay['provider']} payment of K{pay['amount']:g} "
                        f"on {pay['date'].isoformat()} (ref {pay['ref']}) has not reached the account."
                        if pay else "Caller reported a payment. No pending mobile money payment was found."
                    )
                t = Ticket(id=short_id(db, Ticket, "TCK"), company_id=company.id, call_id=call.id, kind=kind,
                           account_no=ev.data.get("account_no"), summary=summary, crm_ref=ev.data["crm_ref"],
                           status="open", is_mock=call.is_mock)
                db.add(t)
                db.flush()
                self.hub.publish(company.id, {"type": "ticket.created", "ticket": ticket_dict(t)})
            elif ev.kind == "handover":
                call.status = "waiting_for_staff"
                call.handover_at = utcnow()
                call.handover_reason = ev.data["reason"]
                call.handover_summary = self._summary(db, call, rt)
                record_audit(db, company.id, kind="call", op="handover", call_id=call.id, actor_type="agent",
                             actor_name="Tumi", summary=f"Handed to staff: {ev.data['reason']}")
            elif ev.kind == "call_ended":
                ended = True
        self.save_crm(company)
        db.flush()
        if ended:
            # the caller said goodbye; end after the closing line is stored
            rt_outcome = self._outcome(call, rt, "Caller said goodbye")
            self.runtimes.pop(call.id, None)
            call.status = "ended"
            call.outcome = rt_outcome
            call.ended_at = utcnow()
            call.end_reason = "Caller said goodbye"
            record_audit(db, company.id, kind="call", op="call_ended", call_id=call.id, actor_type="agent",
                         actor_name="Tumi", summary=f"Call ended: caller said goodbye. Outcome: {rt_outcome.replace('_', ' ')}.")
        return turns

    # --- helpers -------------------------------------------------------------------
    def _add_turn(self, db: Session, call: Call, *, speaker: str, lang: str, text: str, confidence: float | None,
                  typed: bool, step: str | None, gloss: str | None = None, line_key: str | None = None,
                  review_status: str | None = None, staff_name: str | None = None) -> Turn:
        seq = (db.scalar(select(func.max(Turn.seq)).where(Turn.call_id == call.id)) or 0) + 1
        turn = Turn(call_id=call.id, company_id=call.company_id, seq=seq, speaker=speaker, lang=lang, text=text,
                    gloss=gloss, confidence=confidence, typed=typed, line_key=line_key, review_status=review_status,
                    step=step, staff_name=staff_name, at=utcnow())
        db.add(turn)
        db.flush()
        call.turn_count = seq
        return turn

    def _publish_turns(self, company_id: str, call: Call, turns: list[Turn]) -> None:
        for t in turns:
            self.hub.publish(company_id, {"type": "call.turn", "call_id": call.id, "turn": turn_dict(t)})
        self.hub.publish(company_id, {"type": "call.updated", "call": call_summary(call)})

    def publish_started_turns(self, company_id: str, call: Call, db: Session) -> None:
        turns = db.scalars(select(Turn).where(Turn.call_id == call.id).order_by(Turn.seq)).all()
        self._publish_turns(company_id, call, list(turns))

    def _summary(self, db: Session, call: Call, rt: CallRuntime | None) -> str:
        parts = []
        intents = []
        for i in (rt.caller_intents if rt else []):
            if i not in intents and i != "human":
                intents.append(i)
        if intents:
            parts.append("Caller asked about " + ", ".join(INTENT_WORDS[i] for i in intents) + ".")
        else:
            parts.append("Caller's request was not understood.")
        parts.append(f"Verified: account {mask_account(call.account_no)}." if call.account_no else "Caller not verified.")
        last = db.scalars(select(Turn).where(Turn.call_id == call.id, Turn.speaker == "caller")
                          .order_by(Turn.seq.desc()).limit(1)).first()
        if last is not None:
            parts.append(f"Last said: “{last.text}”")
        return " ".join(parts)

    @staticmethod
    def _outcome(call: Call, rt: CallRuntime | None, reason: str) -> str:
        if call.taken_over_by:
            return "handled_by_staff"
        if call.handover_at:
            return "handed_over"
        if rt is not None and sum(rt.dialogue.actions.values()) > 0:
            return "resolved"
        if "goodbye" in reason.lower():
            return "no_action"
        return "dropped"


def reconcile_promises(db: Session, company: Company, crm: CRM, actor: User | None) -> dict[str, int]:
    """Set kept/missed only from the company system's payment records."""
    counts = {"kept": 0, "missed": 0, "unchanged": 0}
    through = crm.statement_through()
    for p in db.scalars(select(PromiseToPay).where(PromiseToPay.company_id == company.id,
                                                   PromiseToPay.status == "upcoming")).all():
        start = p.created_at.astimezone(LUSAKA).date()
        payments = crm.payments_between(p.account_no, start, min(p.due_date, through))
        total = sum(x.amount for x in payments)
        evidence = {"statement_through": through.isoformat(), "paid_total": total,
                    "payments": [{"ref": x.ref, "amount": x.amount, "provider": x.provider,
                                  "paid_on": x.paid_on.isoformat()} for x in payments]}
        if total >= p.amount:
            p.status = "kept"
        elif through >= p.due_date:
            p.status = "missed"
        else:
            counts["unchanged"] += 1
            continue
        counts[p.status] += 1
        p.status_evidence = evidence
        p.status_set_at = utcnow()
        record_audit(
            db, company.id, kind="promise", op=f"promise_{p.status}", actor=actor,
            actor_name=None if actor else "Payment sync",
            summary=(f"{p.id} marked {p.status}: K{total:g} paid of K{p.amount:g} by {p.due_date.isoformat()}, "
                     f"per company payment records through {through.isoformat()}."),
            details={"promise_id": p.id, "payments": [x.ref for x in payments]},
        )
    db.commit()
    return counts


def purge_expired_recordings(db: Session, now: datetime | None = None) -> int:
    """Delete recordings past the company's retention period (files and rows)."""
    from .db import Recording, UploadedRecording
    from pathlib import Path

    now = now or datetime.now(timezone.utc)
    expired = [
        *db.scalars(select(Recording).where(Recording.delete_after <= now)).all(),
        *db.scalars(select(UploadedRecording).where(UploadedRecording.delete_after <= now)).all(),
    ]
    for rec in expired:
        try:
            Path(rec.path).unlink(missing_ok=True)
        except OSError:
            continue
        record_audit(db, rec.company_id, kind="data", op="recording_deleted", call_id=getattr(rec, "call_id", None),
                     summary=f"Recording {rec.id} deleted at the end of the retention period.")
        db.delete(rec)
    db.commit()
    return len(expired)


def retention_deadline(company: Company, start: datetime) -> datetime:
    return start + timedelta(days=company.retention_days)

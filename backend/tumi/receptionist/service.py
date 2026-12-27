"""What Retell can ask Tumi to do, and how Retell's calls are stored.

Every function Retell calls is an explicit, audited operation, in the same
spirit as `tumi.gateway`: it either returns facts from the company system or
refuses with a reason, and it writes a redacted audit entry either way. The
language model never touches the service desk directly.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, attributes

from ..audit import mask_phone, redact, redact_text
from ..calls import record_audit
from ..db import Call, Company, PhoneNumber, RetellCall, ServiceDeskRow, Ticket, Turn, short_id, utcnow
from ..serialize import audit_dict, call_summary, ticket_dict
from . import desk as deskmod
from . import retell
from .desk import DeskError, MockServiceDesk, TRADES

AGENT_NAME = "Tumi"


def desk_now(settings) -> datetime:
    try:
        return datetime.now(ZoneInfo(settings.desk_timezone))
    except ZoneInfoNotFoundError:
        return datetime.now(timezone.utc)


# --- the company system ---------------------------------------------------------

def load_desk(db: Session, company: Company) -> MockServiceDesk:
    row = db.get(ServiceDeskRow, company.id)
    return MockServiceDesk(state=row.state if row and row.state else None)


def save_desk(db: Session, company: Company, d: MockServiceDesk) -> None:
    row = db.get(ServiceDeskRow, company.id)
    if row is None:
        row = ServiceDeskRow(company_id=company.id, state=d.export_state())
        db.add(row)
    else:
        row.state = d.export_state()
        attributes.flag_modified(row, "state")
    row.updated_at = utcnow()


# --- calls ------------------------------------------------------------------------

def resolve_company(db: Session, settings, call: dict[str, Any]) -> Company | None:
    """The company a Retell call belongs to: by the number dialled, else the configured default."""
    to_number = str(call.get("to_number") or "").strip()
    if to_number:
        number = db.scalar(select(PhoneNumber).where(PhoneNumber.e164 == to_number))
        if number is not None:
            return db.get(Company, number.company_id)
    default = settings.retell_default_company
    if default:
        return db.get(Company, default) or db.scalar(select(Company).where(Company.name == default))
    return None


def ensure_call(db: Session, st, payload: dict[str, Any]) -> tuple[Call, Company, RetellCall] | None:
    """Find or create the Tumi call for a Retell call. None if no company owns it."""
    retell_id = str(payload.get("call_id") or "").strip()
    if not retell_id:
        return None
    link = db.get(RetellCall, retell_id)
    if link is not None:
        call = db.get(Call, link.call_id)
        company = db.get(Company, link.company_id)
        return (call, company, link) if call and company else None
    company = resolve_company(db, st.settings, payload)
    if company is None:
        return None
    started = payload.get("start_timestamp")
    call = Call(
        id=short_id(db, Call, "CALL"), company_id=company.id, channel="phone", is_mock=st.settings.is_mock,
        status="active", step="menu", language="en", caller_ref=mask_phone(payload.get("from_number")),
        started_at=datetime.fromtimestamp(started / 1000, timezone.utc) if isinstance(started, (int, float)) else utcnow(),
    )
    db.add(call)
    db.flush()
    link = RetellCall(retell_call_id=retell_id, call_id=call.id, company_id=company.id,
                      from_number=str(payload.get("from_number") or "") or None, turn_ids=[])
    db.add(link)
    record_audit(db, company.id, kind="call", op="call_started", call_id=call.id, actor_type="agent",
                 actor_name=AGENT_NAME, summary="Call started (phone, receptionist).")
    try:
        db.commit()
    except IntegrityError:  # another request for the same call created it first
        db.rollback()
        link = db.get(RetellCall, retell_id)
        if link is None:
            return None
        return db.get(Call, link.call_id), db.get(Company, link.company_id), link  # type: ignore[return-value]
    st.hub.publish(company.id, {"type": "call.started", "call": call_summary(call)})
    return call, company, link


def sync_transcript(db: Session, st, call: Call, link: RetellCall, payload: dict[str, Any]) -> int:
    """Store new transcript lines, and correct lines Retell has revised. Returns turns added."""
    items = retell.transcript_items(payload)
    ids: list[int] = list(link.turn_ids or [])
    changed: list[Turn] = []
    added = 0
    for index, (speaker, content) in enumerate(items):
        text = redact_text(content)
        if index < len(ids):
            turn = db.get(Turn, ids[index])
            if turn is not None and turn.text != text:
                turn.text = text
                changed.append(turn)
            continue
        turn = st.calls._add_turn(db, call, speaker=speaker, lang="en", text=text, confidence=None,
                                  typed=False, step=call.step)
        ids.append(turn.id)
        changed.append(turn)
        added += 1
    if changed:
        link.turn_ids = ids
        attributes.flag_modified(link, "turn_ids")
        db.commit()
        st.calls._publish_turns(call.company_id, call, changed)
    return added


def handle_event(db: Session, st, event: str, payload: dict[str, Any]) -> str:
    """Apply a Retell webhook event. Returns what happened, for logs and tests."""
    found = ensure_call(db, st, payload)
    if found is None:
        return "ignored: no company for this call"
    call, company, link = found
    if event in ("call_started", "transcript_updated"):
        sync_transcript(db, st, call, link, payload)
        return "stored"
    if event == "call_ended":
        sync_transcript(db, st, call, link, payload)
        if call.status != "ended":
            reason = retell.end_reason(payload.get("disconnection_reason"))
            if payload.get("disconnection_reason") == "call_transfer" and call.handover_at is None:
                _handover(db, st, company, call, "Call transferred to staff.")
            has_tickets = db.scalar(select(Ticket.id).where(Ticket.call_id == call.id).limit(1)) is not None
            if call.taken_over_by:
                call.outcome = "handled_by_staff"
            elif call.handover_at:
                call.outcome = "handed_over"
            elif has_tickets:
                call.outcome = "resolved"
            else:
                call.outcome = "no_action" if call.turn_count >= 2 else "dropped"
            call.status = "ended"
            ended = payload.get("end_timestamp")
            call.ended_at = datetime.fromtimestamp(ended / 1000, timezone.utc) if isinstance(ended, (int, float)) else utcnow()
            call.end_reason = reason
            if call.step != "handover":
                call.step = "closing"
            link.from_number = None
            record_audit(db, company.id, kind="call", op="call_ended", call_id=call.id, actor_type="agent",
                         actor_name=AGENT_NAME, summary=f"Call ended: {reason}. Outcome: {call.outcome.replace('_', ' ')}.")
            db.commit()
            st.hub.publish(company.id, {"type": "call.updated", "call": call_summary(call)})
        return "ended"
    if event == "call_analyzed":
        summary = str((payload.get("call_analysis") or {}).get("call_summary") or "").strip()
        if summary:
            summary = redact_text(summary)
            if call.handover_at is not None:
                call.handover_summary = summary
            record_audit(db, company.id, kind="call", op="call_summary", call_id=call.id, actor_type="agent",
                         actor_name=AGENT_NAME, summary=f"Summary: {summary}")
            db.commit()
            st.hub.publish(company.id, {"type": "call.updated", "call": call_summary(call)})
        return "summarised"
    return f"ignored: {event}"


# --- operations Retell can request ---------------------------------------------------

def _decide(db: Session, st, company: Company, call: Call, op: str, allowed: bool, reason: str,
            details: dict[str, Any] | None = None) -> None:
    ev = record_audit(db, company.id, kind="gateway", op=op, call_id=call.id, allowed=allowed, actor_type="agent",
                      actor_name=AGENT_NAME, summary=redact_text(reason), details=redact(details or {}))
    db.flush()
    st.hub.publish(company.id, {"type": "call.gateway", "call_id": call.id, "decision": audit_dict(ev)})


def _handover(db: Session, st, company: Company, call: Call, reason: str) -> None:
    if call.handover_at is None:
        call.handover_at = utcnow()
        call.handover_reason = reason[:300]
        last = db.scalars(select(Turn).where(Turn.call_id == call.id, Turn.speaker == "caller")
                          .order_by(Turn.seq.desc()).limit(1)).first()
        call.handover_summary = reason + (f" Last said: “{last.text}”" if last else "")
        record_audit(db, company.id, kind="call", op="handover", call_id=call.id, actor_type="agent",
                     actor_name=AGENT_NAME, summary=f"Handed to staff: {reason}")
    if call.status == "active":
        call.status = "waiting_for_staff"
    call.step = "handover"


def _ticket(db: Session, st, company: Company, call: Call, summary: str, ref: str) -> Ticket:
    t = Ticket(id=short_id(db, Ticket, "TCK"), company_id=company.id, call_id=call.id, kind="fault",
               summary=summary, crm_ref=ref, status="open", is_mock=call.is_mock)
    db.add(t)
    db.flush()
    st.hub.publish(company.id, {"type": "ticket.created", "ticket": ticket_dict(t)})
    return t


def _text(args: dict[str, Any], key: str, limit: int = 500) -> str:
    return " ".join(str(args.get(key) or "").split())[:limit]


def _transfer_hint(company: Company) -> str:
    return ("Transfer the call to staff now." if company.staff_transfer_number
            else "Tell the caller a member of staff will call them back straight away, and confirm their number.")


def op_lookup_caller(db, st, company, call, link, d, args) -> dict[str, Any]:
    customer = d.find_customer(link.from_number)
    if customer is None:
        _decide(db, st, company, call, "lookup_caller", True, "No customer on file for the caller's phone number.",
                {"caller_phone": link.from_number})
        return {"ok": True, "known_customer": False,
                "say": "This is a new caller. Ask for their name and the service address."}
    street = re.sub(r"^\d+\s+", "", customer["address"]).split(",")[0]
    _decide(db, st, company, call, "lookup_caller", True, "Caller's phone number matched a customer on file.",
            {"caller_phone": link.from_number})
    return {"ok": True, "known_customer": True, "first_name": customer["name"].split()[0], "street_on_file": street,
            "last_service": customer["last_service"],
            "say": "Greet them by first name. Ask them to confirm the full service address; only the street is given here."}


def op_triage_problem(db, st, company, call, link, d, args) -> dict[str, Any]:
    problem = _text(args, "problem")
    if not problem:
        return {"ok": False, "error": "Ask the caller to describe the problem first."}
    t = deskmod.triage(problem)
    _decide(db, st, company, call, "triage_problem", True, f"Rated {t.level}: {t.reason}.", {"problem": problem})
    out: dict[str, Any] = {"ok": True, "urgency": t.level, "reason": t.reason, "service_type": t.trade}
    if t.is_emergency:
        _handover(db, st, company, call, f"Emergency: {t.reason}.")
        out["safety_instructions"] = t.safety
        out["say"] = ((t.safety + " ") if t.safety else "") + "Do not book a visit. " + _transfer_hint(company)
    elif t.level == deskmod.URGENT:
        out["say"] = "Offer the earliest available visit. If none suits, log a service request for a callback today."
    else:
        out["say"] = "Offer to book a visit at a time that suits the caller."
    return out


def op_check_availability(db, st, company, call, link, d, args) -> dict[str, Any]:
    trade = _text(args, "service_type", 20).lower()
    if trade not in TRADES:
        return {"ok": False, "error": "service_type must be 'plumbing' or 'hvac'."}
    earliest: date | None = None
    raw = _text(args, "earliest_date", 10)
    if raw:
        try:
            earliest = date.fromisoformat(raw)
        except ValueError:
            return {"ok": False, "error": "earliest_date must look like 2027-01-15."}
    slots = d.available_slots(trade, desk_now(st.settings), earliest=earliest)
    _decide(db, st, company, call, "check_availability", True, f"{len(slots)} open {TRADES[trade].lower()} visit time(s) found.",
            {"service_type": trade})
    if not slots:
        return {"ok": True, "slots": [], "say": "No visit times are open. Log a service request so staff can call back."}
    return {"ok": True, "slots": [{"slot_id": s.slot_id, "when": s.spoken} for s in slots],
            "say": "Offer these times. Book only the one the caller chooses, using its slot_id."}


def op_book_visit(db, st, company, call, link, d, args) -> dict[str, Any]:
    name, address, problem = _text(args, "name", 120), _text(args, "address", 200), _text(args, "problem")
    missing = [label for label, v in (("the caller's name", name), ("the service address", address),
                                      ("a description of the problem", problem)) if not v]
    if missing:
        return {"ok": False, "error": "Still needed: " + ", ".join(missing) + "."}
    slot = deskmod.parse_slot_id(_text(args, "slot_id", 40))
    if slot is None:
        return {"ok": False, "error": "Unknown slot_id. Call check_availability and use a slot_id from its answer."}
    details = {"slot_id": slot.slot_id, "problem": problem}
    t = deskmod.triage(problem)
    if t.is_emergency:
        _handover(db, st, company, call, f"Emergency: {t.reason}.")
        _decide(db, st, company, call, "book_visit", False, "Emergencies are handed to staff, not booked.", details)
        return {"ok": False, "error": "This is an emergency, so it is not booked as a visit.",
                "safety_instructions": t.safety, "say": ((t.safety + " ") if t.safety else "") + _transfer_hint(company)}
    existing = d.booking_for_call(call.id, slot.slot_id)
    if existing is not None:
        return {"ok": True, "booking_ref": existing["ref"], "when": slot.spoken, "say": "This visit is already booked."}
    try:
        booking = d.book(slot, desk_now(st.settings), call_id=call.id, name=name, address=address, problem=problem,
                         phone=link.from_number)
    except DeskError as exc:
        _decide(db, st, company, call, "book_visit", False, str(exc), details)
        alternatives = d.available_slots(slot.trade, desk_now(st.settings))
        return {"ok": False, "error": str(exc), "slots": [{"slot_id": s.slot_id, "when": s.spoken} for s in alternatives],
                "say": "Apologise and offer these times instead."}
    save_desk(db, company, d)
    _ticket(db, st, company, call,
            f"Visit booked: {TRADES[slot.trade]}, {slot.spoken}. {name}, {address}. Problem: {problem}"
            + (f" ({t.level})" if t.level != deskmod.ROUTINE else ""), booking["ref"])
    _decide(db, st, company, call, "book_visit", True, "Time was open; visit booked.", {**details, "crm_ref": booking["ref"]})
    return {"ok": True, "booking_ref": booking["ref"], "when": slot.spoken,
            "say": "Read the day and time window back to the caller and give them the booking reference."}


def op_log_service_request(db, st, company, call, link, d, args) -> dict[str, Any]:
    problem = _text(args, "problem")
    if not problem:
        return {"ok": False, "error": "Ask the caller to describe the problem first."}
    name, address, callback = _text(args, "name", 120), _text(args, "address", 200), _text(args, "callback_number", 32)
    t = deskmod.triage(problem)
    ref = d.log_request(call_id=call.id, level=t.level, problem=problem, name=name or None, address=address or None)
    save_desk(db, company, d)
    who = ", ".join(x for x in (name, address) if x) or "Caller details not given"
    _ticket(db, st, company, call,
            f"{t.level.capitalize()} callback requested. {who}. Problem: {problem}"
            + (f" Call back on {callback}." if callback else ""), ref)
    _decide(db, st, company, call, "log_service_request", True, f"Service request logged as {t.level}.",
            {"problem": problem, "crm_ref": ref})
    out: dict[str, Any] = {"ok": True, "request_ref": ref, "urgency": t.level}
    if t.is_emergency:
        _handover(db, st, company, call, f"Emergency: {t.reason}.")
        out["safety_instructions"] = t.safety
        out["say"] = ((t.safety + " ") if t.safety else "") + _transfer_hint(company)
    else:
        out["say"] = "Tell the caller the request is logged and staff will call them back, and give the reference."
    return out


def op_request_handover(db, st, company, call, link, d, args) -> dict[str, Any]:
    reason = _text(args, "reason", 250) or "Caller asked to speak to a person."
    _handover(db, st, company, call, reason)
    _decide(db, st, company, call, "request_handover", True, "Call placed in the handover queue.", {"reason": reason})
    return {"ok": True, "queued": True, "can_transfer": bool(company.staff_transfer_number), "say": _transfer_hint(company)}


OPERATIONS: dict[str, Callable[..., dict[str, Any]]] = {
    "lookup_caller": op_lookup_caller,
    "triage_problem": op_triage_problem,
    "check_availability": op_check_availability,
    "book_visit": op_book_visit,
    "log_service_request": op_log_service_request,
    "request_handover": op_request_handover,
}


def run_function(db: Session, st, name: str, args: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    op = OPERATIONS.get(name)
    if op is None:
        return {"ok": False, "error": f"Unknown function '{name}'."}
    found = ensure_call(db, st, payload)
    if found is None:
        return {"ok": False, "error": "This phone line is not set up in Tumi yet.",
                "say": "Apologise, say the booking system is unavailable, and offer to take a message."}
    call, company, link = found
    if call.status == "ended":
        return {"ok": False, "error": "This call has ended."}
    sync_transcript(db, st, call, link, payload)
    d = load_desk(db, company)
    result = op(db, st, company, call, link, d, args if isinstance(args, dict) else {})
    db.commit()
    st.hub.publish(company.id, {"type": "call.updated", "call": call_summary(call)})
    return result

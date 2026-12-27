"""Today, calls, handovers, the text simulator and the live WebSocket."""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import can, roles_for, user_for_token
from ..calls import LUSAKA, CallNotRunning, CallStateError, lusaka_today, reconcile_promises, record_audit
from ..crm import CRMError, MockCRM
from ..db import AuditEvent, Call, PromiseToPay, Recording, RetellCall, Ticket, Turn, User
from ..dialogue import STEPS
from ..prompts import LANGUAGES
from ..serialize import audit_dict, call_summary, iso, promise_dict, recording_dict, ticket_dict, turn_dict
from ..telephony.twilio import TwilioClient
from .deps import COOKIE, company_of, current_user, get_db, require, scoped, scoped_get, state

router = APIRouter(prefix="/api")


def _staff_names(db: Session, calls: list[Call]) -> dict[str, str]:
    ids = {c.taken_over_by for c in calls if c.taken_over_by}
    if not ids:
        return {}
    return {u.id: u.name for u in db.scalars(select(User).where(User.id.in_(ids))).all()}


# --- Today ---------------------------------------------------------------------------

@router.get("/today")
def today(user: User = Depends(current_user), db: Session = Depends(get_db)):
    day = lusaka_today()
    start = datetime.combine(day, time.min, tzinfo=LUSAKA).astimezone(timezone.utc)
    calls_q = scoped(select(Call), Call, user).where(Call.started_at >= start)
    calls = db.scalars(calls_q).all()
    ended = [c for c in calls if c.status == "ended"]
    resolved = [c for c in ended if c.outcome == "resolved"]
    by_lang: dict[str, int] = {}
    by_hour: dict[int, int] = {}
    for c in calls:
        by_lang[c.language] = by_lang.get(c.language, 0) + 1
        hour = c.started_at.astimezone(LUSAKA).hour
        by_hour[hour] = by_hour.get(hour, 0) + 1
    count = lambda model, col: db.scalar(scoped(select(func.count()).select_from(model), model, user).where(col >= start)) or 0  # noqa: E731
    total_ever = db.scalar(scoped(select(func.count()).select_from(Call), Call, user)) or 0
    waiting = db.scalar(scoped(select(func.count()).select_from(Call), Call, user).where(Call.status == "waiting_for_staff")) or 0
    active = db.scalar(scoped(select(func.count()).select_from(Call), Call, user).where(Call.status.in_(["active", "with_staff"]))) or 0
    recent = db.scalars(scoped(select(Call), Call, user).order_by(Call.started_at.desc()).limit(6)).all()
    return {
        "date": day.isoformat(),
        "total_calls_ever": total_ever,
        "calls_handled": len(calls),
        "calls_ended": len(ended),
        "resolved_without_staff": len(resolved),
        "handovers": count(Call, Call.handover_at),
        "promises_recorded": count(PromiseToPay, PromiseToPay.created_at),
        "tickets_opened": count(Ticket, Ticket.created_at),
        "by_language": [{"language": k, "label": LANGUAGES.get(k, k), "calls": v}
                        for k, v in sorted(by_lang.items(), key=lambda kv: -kv[1])],
        "by_hour": [{"hour": h, "calls": by_hour.get(h, 0)} for h in range(24)],
        "includes_mock": any(c.is_mock for c in calls),
        "waiting_now": waiting,
        "active_now": active,
        "recent": [call_summary(c) for c in recent],
    }


# --- Calls -----------------------------------------------------------------------------

@router.get("/calls")
def list_calls(q: str | None = None, status: str | None = None, language: str | None = None,
               outcome: str | None = None, channel: str | None = None, limit: int = 50, offset: int = 0,
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = scoped(select(Call), Call, user)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(Call.id.ilike(like), Call.account_no.ilike(like), Call.handover_summary.ilike(like)))
    if status == "live":
        query = query.where(Call.status != "ended")
    elif status:
        query = query.where(Call.status.in_(status.split(",")))
    if language:
        query = query.where(Call.language == language)
    if outcome:
        query = query.where(Call.outcome == outcome)
    if channel:
        query = query.where(Call.channel == channel)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Call.started_at.desc()).limit(min(limit, 200)).offset(offset)).all()
    names = _staff_names(db, list(rows))
    return {"items": [call_summary(c, names.get(c.taken_over_by or "")) for c in rows], "total": total,
            "steps": STEPS}


@router.get("/calls/{call_id}")
def call_detail(call_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    call = scoped_get(db, Call, call_id, user, "Call")
    turns = db.scalars(select(Turn).where(Turn.call_id == call.id).order_by(Turn.seq)).all()
    events = db.scalars(select(AuditEvent).where(AuditEvent.call_id == call.id, AuditEvent.company_id == user.company_id)
                        .order_by(AuditEvent.at, AuditEvent.id)).all()
    promises = db.scalars(select(PromiseToPay).where(PromiseToPay.call_id == call.id)).all()
    tickets = db.scalars(select(Ticket).where(Ticket.call_id == call.id)).all()
    recording = db.scalar(select(Recording).where(Recording.call_id == call.id))
    names = _staff_names(db, [call])
    return {
        "call": call_summary(call, names.get(call.taken_over_by or "")),
        "turns": [turn_dict(t) for t in turns],
        "gateway": [audit_dict(e) for e in events if e.kind == "gateway"],
        "events": [audit_dict(e) for e in events if e.kind != "gateway"],
        "promises": [promise_dict(p) for p in promises],
        "tickets": [ticket_dict(t) for t in tickets],
        "recording": recording_dict(recording) if recording else None,
        "steps": STEPS,
    }


@router.get("/calls/{call_id}/audio")
def call_audio(call_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    call = scoped_get(db, Call, call_id, user, "Call")
    rec = db.scalar(select(Recording).where(Recording.call_id == call.id, Recording.company_id == user.company_id))
    if rec is None or not Path(rec.path).exists():
        raise HTTPException(status_code=404, detail="No recording for this call.")
    return FileResponse(rec.path, media_type="audio/wav", filename=f"{call.id}.wav")


@router.post("/calls/{call_id}/takeover")
async def take_over(call_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = state(request)
    call = scoped_get(db, Call, call_id, user, "Call")
    needed = "calls.take_over_live" if call.status == "active" else "handover.handle"
    if not can(user.role, needed):
        raise HTTPException(status_code=403, detail={"message": "You don't have access to this action.",
                                                     "roles": roles_for(needed)})
    company = company_of(db, user)
    on_retell = db.scalar(select(RetellCall.call_id).where(RetellCall.call_id == call.id)) is not None
    if on_retell:
        # Receptionist calls are carried by Retell, which transfers the caller itself when Tumi
        # hands over. Staff claim the call here; pulling a live call away from the agent is not built yet.
        if call.status == "active":
            raise HTTPException(status_code=409, detail="This call is still with Tumi. It can be taken once Tumi hands it over.")
    elif call.channel == "phone":
        if not st.settings.twilio_configured:
            raise HTTPException(status_code=409, detail="Twilio is not connected, so the call can't be transferred.")
        if not company.staff_transfer_number:
            raise HTTPException(status_code=409, detail="Set a staff transfer number in Settings first.")
        try:
            client = TwilioClient(st.settings.twilio_account_sid or "", st.settings.twilio_auth_token or "")
            await run_in_threadpool(client.transfer, call.twilio_call_sid or "", company.staff_transfer_number)
        except Exception:
            raise HTTPException(status_code=502, detail="Twilio didn't accept the transfer. The call is still with Tumi.")
    try:
        st.calls.take_over(db, company, call, user)
    except CallStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"call": call_summary(call, user.name)}


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/calls/{call_id}/staff-turns")
def staff_turn(call_id: str, body: TextIn, request: Request, user: User = Depends(require("handover.handle")),
               db: Session = Depends(get_db)):
    call = scoped_get(db, Call, call_id, user, "Call")
    if call.channel == "phone":
        raise HTTPException(status_code=409, detail="On phone calls you speak to the caller on your own phone after the transfer.")
    try:
        turn = state(request).calls.staff_turn(db, company_of(db, user), call, user, body.text.strip())
    except CallStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"turn": turn_dict(turn)}


@router.post("/calls/{call_id}/end")
def end_call(call_id: str, request: Request, user: User = Depends(require("handover.handle")), db: Session = Depends(get_db)):
    call = scoped_get(db, Call, call_id, user, "Call")
    if call.status == "active":
        raise HTTPException(status_code=409, detail="Tumi is still handling this call. Take over first.")
    if call.status == "with_staff" and call.taken_over_by != user.id and user.role not in ("admin", "supervisor"):
        raise HTTPException(status_code=403, detail={"message": "Only the person handling this call can close it.",
                                                     "roles": ["Admin", "Supervisor"]})
    state(request).calls.end_call(db, company_of(db, user), call, reason=f"Closed by {user.name}", actor=user)
    return {"call": call_summary(call)}


@router.get("/handovers")
def handovers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(scoped(select(Call), Call, user).where(Call.status.in_(["waiting_for_staff", "with_staff"]))
                      .order_by(Call.handover_at)).all()
    names = _staff_names(db, list(rows))
    return {"items": [call_summary(c, names.get(c.taken_over_by or "")) for c in rows]}


# --- Simulator ----------------------------------------------------------------------------

def _mock_crm(request: Request, db: Session, user: User) -> MockCRM:
    st = state(request)
    crm = st.calls.crm_for(db, company_of(db, user))
    if not isinstance(crm, MockCRM):
        raise HTTPException(status_code=409, detail="This tool works only with the mock company system.")
    return crm


@router.get("/simulator/accounts")
def sim_accounts(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    crm = _mock_crm(request, db, user)
    db.commit()
    return {"mock": True, "items": [
        {"account_no": a.account_no, "name": a.name, "phone": a.phone, "balance": a.balance,
         "paid_until": a.paid_until.isoformat(), "paid_up": a.paid_up, "product": a.product,
         "pending_payments": len(crm.pending_payments(a.account_no))}
        for a in crm.list_accounts()
    ]}


class SimStartIn(BaseModel):
    caller_phone: str = Field(min_length=5, max_length=20)


@router.post("/simulator/calls")
def sim_start(body: SimStartIn, request: Request, user: User = Depends(require("simulator.use")), db: Session = Depends(get_db)):
    st = state(request)
    company = company_of(db, user)
    call, _rt = st.calls.start_call(db, company, channel="simulator", caller_phone=body.caller_phone.strip())
    record_audit(db, company.id, kind="call", op="simulator_started", call_id=call.id, actor=user,
                 summary=f"{user.name} started a simulator call.")
    db.commit()
    st.calls.publish_started_turns(company.id, call, db)
    turns = db.scalars(select(Turn).where(Turn.call_id == call.id).order_by(Turn.seq)).all()
    return {"call": call_summary(call), "turns": [turn_dict(t) for t in turns]}


def _sim_call(db: Session, call_id: str, user: User) -> Call:
    call = scoped_get(db, Call, call_id, user, "Call")
    if call.channel != "simulator":
        raise HTTPException(status_code=409, detail="Only simulator calls accept typed caller turns.")
    return call


@router.post("/simulator/calls/{call_id}/turns")
def sim_turn(call_id: str, body: TextIn, request: Request, user: User = Depends(require("simulator.use")),
             db: Session = Depends(get_db)):
    call = _sim_call(db, call_id, user)
    try:
        turns = state(request).calls.caller_turn(db, company_of(db, user), call, body.text.strip(),
                                                 confidence=None, typed=True)
    except CallNotRunning:
        raise HTTPException(status_code=409, detail="This call is no longer running.")
    except CallStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"call": call_summary(call), "turns": [turn_dict(t) for t in turns]}


@router.post("/simulator/calls/{call_id}/hangup")
def sim_hangup(call_id: str, request: Request, user: User = Depends(require("simulator.use")), db: Session = Depends(get_db)):
    call = _sim_call(db, call_id, user)
    state(request).calls.end_call(db, company_of(db, user), call, reason="Caller hung up")
    return {"call": call_summary(call)}


class MockPaymentIn(BaseModel):
    account_no: str = Field(min_length=6, max_length=6)
    amount: float = Field(gt=0, le=100000)
    provider: str = Field(default="Airtel Money", max_length=40)


@router.post("/simulator/payments")
def sim_payment(body: MockPaymentIn, request: Request, user: User = Depends(require("promises.reconcile")),
                db: Session = Depends(get_db)):
    crm = _mock_crm(request, db, user)
    company = company_of(db, user)
    try:
        payment = crm.add_payment(body.account_no, body.amount, body.provider)
    except CRMError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    state(request).calls.save_crm(company)
    record_audit(db, company.id, kind="promise", op="mock_payment_added", actor=user,
                 summary=f"{user.name} added a mock payment of K{body.amount:g} ({body.provider}) to the mock company system.",
                 details={"payment_ref": payment.ref, "mock": True})
    db.commit()
    counts = reconcile_promises(db, company, crm, actor=None)
    state(request).hub.publish(company.id, {"type": "promises.changed"})
    return {"payment": {"ref": payment.ref, "amount": payment.amount, "paid_on": iso(payment.paid_on)},
            "reconciled": counts}


# --- Live WebSocket --------------------------------------------------------------------------

@router.websocket("/ws")
async def live(ws: WebSocket):
    st = ws.app.state.tumi
    db = st.db.SessionLocal()
    try:
        user = user_for_token(db, ws.cookies.get(COOKIE))
        company_id = user.company_id if user else None
    finally:
        db.close()
    if user is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    queue = st.hub.subscribe(company_id)
    await ws.send_json({"type": "hello", "mode": st.settings.mode})

    async def reader():
        while True:
            await ws.receive_text()

    read_task = asyncio.create_task(reader())
    try:
        while not read_task.done():
            try:
                event = await asyncio.wait_for(queue.get(), timeout=25)
            except asyncio.TimeoutError:
                event = {"type": "ping"}
            await ws.send_json(event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        read_task.cancel()
        st.hub.unsubscribe(company_id, queue)

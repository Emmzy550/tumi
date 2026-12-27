"""Promises, tickets and rules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..calls import get_rules, policy_from, reconcile_promises, record_audit
from ..crm import CRMError, NotConnected
from ..db import AuditEvent, PromiseToPay, Ticket, User, utcnow
from ..gateway import Policy
from ..serialize import audit_dict, iso, promise_dict, ticket_dict
from .deps import company_of, current_user, get_db, require, scoped, scoped_get, state

router = APIRouter(prefix="/api")


# --- promises --------------------------------------------------------------------------

@router.get("/promises")
def promises(status: str | None = None, q: str | None = None, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    query = scoped(select(PromiseToPay), PromiseToPay, user)
    if status:
        query = query.where(PromiseToPay.status.in_(status.split(",")))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(PromiseToPay.id.ilike(like) | PromiseToPay.account_no.ilike(like))
    rows = db.scalars(query.order_by(PromiseToPay.due_date, PromiseToPay.created_at)).all()
    counts = dict(db.execute(scoped(select(PromiseToPay.status, func.count()), PromiseToPay, user)
                             .group_by(PromiseToPay.status)).all())
    last_sync = db.scalar(scoped(select(AuditEvent.at), AuditEvent, user)
                          .where(AuditEvent.op == "promises_synced").order_by(AuditEvent.at.desc()).limit(1))
    return {"items": [promise_dict(p) for p in rows],
            "counts": {k: counts.get(k, 0) for k in ("upcoming", "kept", "missed")},
            "last_sync": iso(last_sync)}


@router.post("/promises/reconcile")
def reconcile(request: Request, user: User = Depends(require("promises.reconcile")), db: Session = Depends(get_db)):
    st = state(request)
    company = company_of(db, user)
    try:
        crm = st.calls.crm_for(db, company)
        counts = reconcile_promises(db, company, crm, actor=user)
    except NotConnected as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except CRMError as exc:
        raise HTTPException(status_code=502, detail=f"The company system returned an error: {exc}")
    record_audit(db, company.id, kind="promise", op="promises_synced", actor=user,
                 summary=f"{user.name} checked promises against company payment records: "
                         f"{counts['kept']} kept, {counts['missed']} missed, {counts['unchanged']} still upcoming.")
    db.commit()
    st.hub.publish(company.id, {"type": "promises.changed"})
    return counts


# --- tickets ----------------------------------------------------------------------------

TICKET_STATUSES = ("open", "in_progress", "resolved")


@router.get("/tickets")
def tickets(status: str | None = None, kind: str | None = None, owner: str | None = None,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = scoped(select(Ticket), Ticket, user)
    if status:
        query = query.where(Ticket.status.in_(status.split(",")))
    if kind:
        query = query.where(Ticket.kind == kind)
    if owner == "me":
        query = query.where(Ticket.owner_id == user.id)
    elif owner == "none":
        query = query.where(Ticket.owner_id.is_(None))
    rows = db.scalars(query.order_by(Ticket.created_at.desc())).all()
    owners = {u.id: u for u in db.scalars(scoped(select(User), User, user)).all()}
    return {"items": [ticket_dict(t, owners.get(t.owner_id or "")) for t in rows],
            "staff": [{"id": u.id, "name": u.name} for u in owners.values() if u.active and u.role != "viewer"]}


class TicketPatch(BaseModel):
    status: str | None = None
    owner_id: str | None = Field(default=None)
    clear_owner: bool = False


@router.patch("/tickets/{ticket_id}")
def patch_ticket(ticket_id: str, body: TicketPatch, request: Request, user: User = Depends(require("tickets.update")),
                 db: Session = Depends(get_db)):
    t = scoped_get(db, Ticket, ticket_id, user, "Ticket")
    notes = []
    if body.owner_id is not None or body.clear_owner:
        owner = None
        if body.owner_id:
            owner = db.scalar(scoped(select(User), User, user).where(User.id == body.owner_id, User.active.is_(True)))
            if owner is None:
                raise HTTPException(status_code=404, detail="Team member not found.")
        t.owner_id = owner.id if owner else None
        notes.append(f"owner set to {owner.name}" if owner else "owner cleared")
    if body.status is not None and body.status != t.status:
        if body.status not in TICKET_STATUSES:
            raise HTTPException(status_code=422, detail="Choose open, in progress or resolved.")
        notes.append(f"status from {t.status.replace('_', ' ')} to {body.status.replace('_', ' ')}")
        t.status = body.status
        if body.status == "resolved":
            t.resolved_at = utcnow()
            t.resolved_by = user.name
        else:
            t.resolved_at = None
            t.resolved_by = None
    if notes:
        t.updated_at = utcnow()
        record_audit(db, user.company_id, kind="ticket", op="ticket_updated", actor=user, call_id=t.call_id,
                     summary=f"{user.name} updated {t.id}: {'; '.join(notes)}.", details={"ticket_id": t.id})
    db.commit()
    owner = db.get(User, t.owner_id) if t.owner_id else None
    ticket = ticket_dict(t, owner)
    state(request).hub.publish(user.company_id, {"type": "ticket.updated", "ticket": ticket})
    return ticket


# --- rules --------------------------------------------------------------------------------

RULE_FIELDS = {
    "promise_window_days": ("Promise window", "days"),
    "min_part_payment": ("Minimum part-payment", "ZMW"),
    "max_promises_per_call": ("Promises per call", ""),
    "max_unlocks_per_call": ("Unlock codes per call", ""),
    "max_payment_checks_per_call": ("Payment checks per call", ""),
    "low_confidence_threshold": ("Low-confidence threshold", ""),
}


def _rules_dict(rules) -> dict:
    return {**{k: getattr(rules, k) for k in RULE_FIELDS}, "unlock_only_when_paid_up": True,
            "updated_at": iso(rules.updated_at), "updated_by": rules.updated_by}


@router.get("/rules")
def get_rules_route(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rules = get_rules(db, user.company_id)
    db.commit()
    history = db.scalars(scoped(select(AuditEvent), AuditEvent, user).where(AuditEvent.kind == "rule_change")
                         .order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(50)).all()
    return {"rules": _rules_dict(rules), "history": [audit_dict(e) for e in history]}


class RulesIn(BaseModel):
    promise_window_days: int
    min_part_payment: float
    max_promises_per_call: int
    max_unlocks_per_call: int
    max_payment_checks_per_call: int
    low_confidence_threshold: float


def _fmt(field: str, value) -> str:
    unit = RULE_FIELDS[field][1]
    if field == "low_confidence_threshold":
        return f"{round(value * 100)}%"
    if unit == "ZMW":
        return f"K{value:g}"
    return f"{value:g} {unit}".strip()


@router.put("/rules")
def put_rules(body: RulesIn, user: User = Depends(require("rules.edit")), db: Session = Depends(get_db)):
    proposed = Policy(**body.model_dump())
    errors = proposed.validate()
    if errors:
        raise HTTPException(status_code=422, detail=" ".join(errors))
    rules = get_rules(db, user.company_id)
    changed = []
    for field in RULE_FIELDS:
        old, new = getattr(rules, field), getattr(body, field)
        if old != new:
            setattr(rules, field, new)
            changed.append(field)
            label = RULE_FIELDS[field][0]
            record_audit(db, user.company_id, kind="rule_change", op=f"rule:{field}", actor=user,
                         summary=f"{user.name} changed {label.lower()} from {_fmt(field, old)} to {_fmt(field, new)}.",
                         details={"field": field, "from": old, "to": new})
    if changed:
        rules.updated_at = utcnow()
        rules.updated_by = user.name
    db.commit()
    return {"rules": _rules_dict(rules), "changed": changed, "policy": policy_from(rules).__dict__}

"""Sign-in, app metadata, settings, team, integrations, audit log and search."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import (
    ROLE_LABELS, ROLES, burn_password_check, create_session, end_all_sessions, end_session, find_user_by_email, hash_password,
    password_problem, permissions_for, verify_password,
)
from ..calls import record_audit
from ..db import (
    AuditEvent, Call, PhoneNumber, PromiseToPay, Recording, Ticket, UploadedRecording, User, UserPreference, utcnow,
)
from ..integrations import check_all
from ..serialize import audit_dict, iso, user_dict
from .deps import COOKIE, company_of, current_user, get_db, require, scoped, state

router = APIRouter(prefix="/api")

DATA_POLICY = [
    "Customer recordings are used only to run and improve this service.",
    "Recordings are never sold or shared for advertising.",
    "Recordings are kept for the retention period set below, then deleted automatically.",
    "Callers hear a recording notice at the start of every call.",
    "API keys and tokens stay on the server. They are never shown in the browser, logs or exports.",
]


# --- auth ----------------------------------------------------------------------------

class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    st = state(request)
    key = body.email.strip().lower()
    if not st.limiter.allow(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Wait five minutes and try again.")
    user = find_user_by_email(db, key)
    if user is None:
        burn_password_check(body.password)
    # One message for every failure: it never says whether the email exists.
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="That email and password don't match an active account.")
    st.limiter.reset(key)
    token = create_session(db, user, st.settings.session_hours)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=st.settings.cookie_secure,
                        max_age=st.settings.session_hours * 3600, path="/")
    return {"ok": True}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    end_session(db, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = state(request)
    company = company_of(db, user)
    return {
        "user": {**user_dict(user), "role_label": ROLE_LABELS[user.role]},
        "permissions": permissions_for(user.role),
        "company": {"id": company.id, "name": company.name},
        "mode": st.settings.mode,
        "preferences": _preferences(db, user),
    }


# Preferences a user can set for themselves. Unknown keys are rejected.
PREFERENCES = {"data_policy_notice_dismissed": False}


def _preferences(db: Session, user: User) -> dict:
    rows = db.scalars(select(UserPreference).where(UserPreference.user_id == user.id)).all()
    stored = {r.key: r.value for r in rows if r.key in PREFERENCES}
    return {**PREFERENCES, **stored}


@router.put("/me/preferences")
def put_preferences(body: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
    for key, value in body.items():
        if key not in PREFERENCES or type(value) is not type(PREFERENCES[key]):
            raise HTTPException(status_code=422, detail=f"Unknown preference: {key}.")
        row = db.get(UserPreference, (user.id, key))
        if row is None:
            db.add(UserPreference(user_id=user.id, key=key, value=value))
        else:
            row.value = value
            row.updated_at = utcnow()
    db.commit()
    return {"preferences": _preferences(db, user)}


# --- settings ----------------------------------------------------------------------------

class SettingsIn(BaseModel):
    retention_days: int | None = Field(default=None, ge=7, le=3650)
    staff_transfer_number: str | None = Field(default=None, max_length=20)


E164 = re.compile(r"^\+[1-9]\d{7,14}$")


@router.get("/settings")
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    company = company_of(db, user)
    numbers = db.scalars(scoped(select(PhoneNumber), PhoneNumber, user).order_by(PhoneNumber.created_at)).all()
    return {
        "company": {"name": company.name, "retention_days": company.retention_days,
                    "staff_transfer_number": company.staff_transfer_number},
        "numbers": [{"id": n.id, "e164": n.e164, "label": n.label, "created_at": iso(n.created_at)} for n in numbers],
        "data_policy": DATA_POLICY,
    }


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(require("settings.edit")), db: Session = Depends(get_db)):
    company = company_of(db, user)
    changes = []
    if body.retention_days is not None and body.retention_days != company.retention_days:
        old = company.retention_days
        company.retention_days = body.retention_days
        for rec in db.scalars(scoped(select(Recording), Recording, user)).all():
            rec.delete_after = rec.created_at + timedelta(days=body.retention_days)
        for up in db.scalars(scoped(select(UploadedRecording), UploadedRecording, user)).all():
            up.delete_after = up.created_at + timedelta(days=body.retention_days)
        changes.append(("retention_days", old, body.retention_days))
        record_audit(db, company.id, kind="settings", op="retention_changed", actor=user,
                     summary=f"{user.name} changed the recording retention period from {old} to {body.retention_days} days.",
                     details={"field": "retention_days", "from": old, "to": body.retention_days})
    if body.staff_transfer_number is not None:
        number = body.staff_transfer_number.strip() or None
        if number and not E164.match(number):
            raise HTTPException(status_code=422, detail="Enter the number in international format, like +260971234567.")
        if number != company.staff_transfer_number:
            company.staff_transfer_number = number
            record_audit(db, company.id, kind="settings", op="transfer_number_changed", actor=user,
                         summary=f"{user.name} changed the staff transfer number.")
            changes.append(("staff_transfer_number", None, None))
    db.commit()
    return {"ok": True, "changed": len(changes)}


class NumberIn(BaseModel):
    e164: str = Field(max_length=20)
    label: str = Field(min_length=1, max_length=100)


@router.post("/settings/numbers")
def add_number(body: NumberIn, user: User = Depends(require("settings.edit")), db: Session = Depends(get_db)):
    e164 = body.e164.strip()
    if not E164.match(e164):
        raise HTTPException(status_code=422, detail="Enter the number in international format, like +260211123456.")
    if db.scalar(select(PhoneNumber).where(PhoneNumber.e164 == e164)) is not None:
        raise HTTPException(status_code=409, detail="That number is already in use.")
    n = PhoneNumber(company_id=user.company_id, e164=e164, label=body.label.strip())
    db.add(n)
    record_audit(db, user.company_id, kind="settings", op="number_added", actor=user,
                 summary=f"{user.name} added phone number {e164} ({n.label}).")
    db.commit()
    return {"id": n.id}


@router.delete("/settings/numbers/{number_id}")
def delete_number(number_id: str, user: User = Depends(require("settings.edit")), db: Session = Depends(get_db)):
    n = db.scalar(scoped(select(PhoneNumber), PhoneNumber, user).where(PhoneNumber.id == number_id))
    if n is None:
        raise HTTPException(status_code=404, detail="Phone number not found.")
    record_audit(db, user.company_id, kind="settings", op="number_removed", actor=user,
                 summary=f"{user.name} removed phone number {n.e164}.")
    db.delete(n)
    db.commit()
    return {"ok": True}


@router.get("/integrations")
async def integrations(request: Request, refresh: bool = False, user: User = Depends(current_user)):
    st = state(request)
    if refresh and "integrations.manage" not in permissions_for(user.role):
        raise HTTPException(status_code=403, detail={"message": "You don't have access to this action.", "roles": ["Admin"]})
    if refresh or "items" not in st.integration_cache:
        st.integration_cache["items"] = await run_in_threadpool(check_all, st.settings)
    return {"mode": st.settings.mode, "items": st.integration_cache["items"]}


# --- team -------------------------------------------------------------------------------

class NewUserIn(BaseModel):
    email: str = Field(max_length=254)
    name: str = Field(min_length=1, max_length=200)
    role: str
    password: str = Field(max_length=200)


class UserPatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    role: str | None = None
    active: bool | None = None
    password: str | None = Field(default=None, max_length=200)


@router.get("/team")
def team(user: User = Depends(current_user), db: Session = Depends(get_db)):
    users = db.scalars(scoped(select(User), User, user).order_by(User.created_at)).all()
    return {"items": [{**user_dict(u), "role_label": ROLE_LABELS[u.role]} for u in users],
            "roles": [{"id": r, "label": ROLE_LABELS[r]} for r in ROLES]}


@router.post("/team")
def add_user(body: NewUserIn, user: User = Depends(require("team.manage")), db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    if body.role not in ROLES:
        raise HTTPException(status_code=422, detail="Choose a role.")
    if (problem := password_problem(body.password)) is not None:
        raise HTTPException(status_code=422, detail=problem)
    if find_user_by_email(db, email) is not None:
        raise HTTPException(status_code=409, detail="That email is already in use.")
    u = User(company_id=user.company_id, email=email, name=body.name.strip(), role=body.role,
             password_hash=hash_password(body.password))
    db.add(u)
    record_audit(db, user.company_id, kind="team", op="member_added", actor=user,
                 summary=f"{user.name} added {u.name} as {ROLE_LABELS[u.role]}.")
    db.commit()
    return {**user_dict(u), "role_label": ROLE_LABELS[u.role]}


def _active_admins(db: Session, company_id: str) -> int:
    return db.scalar(select(func.count()).select_from(User).where(
        User.company_id == company_id, User.role == "admin", User.active.is_(True))) or 0


@router.patch("/team/{user_id}")
def patch_user(user_id: str, body: UserPatch, user: User = Depends(require("team.manage")), db: Session = Depends(get_db)):
    target = db.scalar(scoped(select(User), User, user).where(User.id == user_id))
    if target is None:
        raise HTTPException(status_code=404, detail="Team member not found.")
    removing_admin = target.role == "admin" and target.active and (
        (body.role is not None and body.role != "admin") or body.active is False)
    if removing_admin and _active_admins(db, user.company_id) <= 1:
        raise HTTPException(status_code=409, detail="Keep at least one active Admin.")
    notes = []
    if body.name is not None and body.name.strip() and body.name.strip() != target.name:
        target.name = body.name.strip()
        notes.append("name")
    if body.role is not None and body.role != target.role:
        if body.role not in ROLES:
            raise HTTPException(status_code=422, detail="Choose a role.")
        notes.append(f"role from {ROLE_LABELS[target.role]} to {ROLE_LABELS[body.role]}")
        target.role = body.role
        end_all_sessions(db, target.id)
    if body.active is not None and body.active != target.active:
        target.active = body.active
        notes.append("access " + ("restored" if body.active else "removed"))
        if not body.active:
            end_all_sessions(db, target.id)
    if body.password:
        if (problem := password_problem(body.password)) is not None:
            raise HTTPException(status_code=422, detail=problem)
        target.password_hash = hash_password(body.password)
        end_all_sessions(db, target.id)
        notes.append("password reset")
    if notes:
        record_audit(db, user.company_id, kind="team", op="member_changed", actor=user,
                     summary=f"{user.name} changed {target.name}: {', '.join(notes)}.")
    db.commit()
    return {**user_dict(target), "role_label": ROLE_LABELS[target.role]}


# --- audit + search -----------------------------------------------------------------------

@router.get("/audit")
def audit_log(kind: str | None = None, call_id: str | None = None, limit: int = 100,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = scoped(select(AuditEvent), AuditEvent, user)
    if kind:
        q = q.where(AuditEvent.kind.in_(kind.split(",")))
    if call_id:
        q = q.where(AuditEvent.call_id == call_id)
    rows = db.scalars(q.order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(min(limit, 500))).all()
    return {"items": [audit_dict(e) for e in rows]}


@router.get("/search")
def search(q: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    term = q.strip()
    if len(term) < 2:
        return {"calls": [], "promises": [], "tickets": []}
    like = f"%{term}%"
    calls = db.scalars(scoped(select(Call), Call, user).where(or_(Call.id.ilike(like), Call.account_no.ilike(like)))
                       .order_by(Call.started_at.desc()).limit(8)).all()
    promises = db.scalars(scoped(select(PromiseToPay), PromiseToPay, user)
                          .where(or_(PromiseToPay.id.ilike(like), PromiseToPay.account_no.ilike(like))).limit(8)).all()
    tickets = db.scalars(scoped(select(Ticket), Ticket, user)
                         .where(or_(Ticket.id.ilike(like), Ticket.account_no.ilike(like), Ticket.summary.ilike(like)))
                         .limit(8)).all()
    return {
        "calls": [{"id": c.id, "account_no": c.account_no, "status": c.status, "started_at": iso(c.started_at)} for c in calls],
        "promises": [{"id": p.id, "account_no": p.account_no, "status": p.status} for p in promises],
        "tickets": [{"id": t.id, "account_no": t.account_no, "kind": t.kind, "status": t.status} for t in tickets],
    }

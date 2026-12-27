"""Database models. PostgreSQL in production; SQLite when DATABASE_URL is unset.

Every tenant-owned table carries company_id, and every query in the API
filters on the signed-in user's company (see tumi.api.deps.scoped).
"""

from __future__ import annotations

import secrets
from datetime import date, datetime, timezone
from typing import Any, Iterator

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
    create_engine, event, select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return secrets.token_hex(8)


class Base(DeclarativeBase):
    pass


@event.listens_for(Base, "load", propagate=True)
def _restore_tz(target: Any, _context: Any) -> None:
    for attr in target.__mapper__.column_attrs:
        value = target.__dict__.get(attr.key)
        if isinstance(value, datetime) and value.tzinfo is None:
            target.__dict__[attr.key] = value.replace(tzinfo=timezone.utc)


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    retention_days: Mapped[int] = mapped_column(Integer, default=90)
    staff_transfer_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mock_crm_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SessionToken(Base):
    __tablename__ = "session_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RuleSet(Base):
    __tablename__ = "rule_sets"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    promise_window_days: Mapped[int] = mapped_column(Integer, default=7)
    min_part_payment: Mapped[float] = mapped_column(Float, default=50.0)
    max_promises_per_call: Mapped[int] = mapped_column(Integer, default=1)
    max_unlocks_per_call: Mapped[int] = mapped_column(Integer, default=1)
    max_payment_checks_per_call: Mapped[int] = mapped_column(Integer, default=1)
    low_confidence_threshold: Mapped[float] = mapped_column(Float, default=0.6)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    actor_type: Mapped[str] = mapped_column(String(20))  # agent | user | system
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(200))
    call_id: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    op: Mapped[str] = mapped_column(String(60))
    allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    summary: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    channel: Mapped[str] = mapped_column(String(20))  # simulator | phone
    is_mock: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), index=True)  # active | waiting_for_staff | with_staff | ended
    step: Mapped[str] = mapped_column(String(30), default="greeting")
    language: Mapped[str] = mapped_column(String(5), default="ny")
    caller_ref: Mapped[str | None] = mapped_column(String(40), nullable=True)  # masked phone
    account_no: Mapped[str | None] = mapped_column(String(20), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    handover_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    handover_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    handover_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    taken_over_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    taken_over_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    twilio_call_sid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    misunderstandings: Mapped[int] = mapped_column(Integer, default=0)
    turn_count: Mapped[int] = mapped_column(Integer, default=0)


class Turn(Base):
    __tablename__ = "turns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(10))  # agent | caller | staff
    lang: Mapped[str] = mapped_column(String(5))
    text: Mapped[str] = mapped_column(Text)
    gloss: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    typed: Mapped[bool] = mapped_column(Boolean, default=False)
    line_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    step: Mapped[str | None] = mapped_column(String(30), nullable=True)
    staff_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PromiseToPay(Base):
    __tablename__ = "promises"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    call_id: Mapped[str | None] = mapped_column(ForeignKey("calls.id"), nullable=True, index=True)
    account_no: Mapped[str] = mapped_column(String(20))
    amount: Mapped[float] = mapped_column(Float)
    due_date: Mapped[date] = mapped_column(Date)
    crm_ref: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="upcoming")  # upcoming | kept | missed
    status_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    call_id: Mapped[str | None] = mapped_column(ForeignKey("calls.id"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # fault | payment_check
    account_no: Mapped[str | None] = mapped_column(String(20), nullable=True)
    summary: Mapped[str] = mapped_column(Text)
    crm_ref: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | in_progress | resolved
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class LineOverrideRow(Base):
    __tablename__ = "line_overrides"
    __table_args__ = (UniqueConstraint("company_id", "key", "lang"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    lang: Mapped[str] = mapped_column(String(5))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    recording_path: Mapped[str | None] = mapped_column(String(400), nullable=True)
    recording_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id"), index=True)
    path: Mapped[str] = mapped_column(String(400))
    duration_ms: Mapped[int] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(5))
    consent: Mapped[str] = mapped_column(String(20), default="notice_given")  # notice_given | declined
    transcription_status: Mapped[str] = mapped_column(String(20), default="not_started")
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    speaker_group: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delete_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UploadedRecording(Base):
    """Recordings uploaded by staff (e.g. from field consent sessions), not from calls."""

    __tablename__ = "uploaded_recordings"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    batch_id: Mapped[str] = mapped_column(String(32), index=True)
    path: Mapped[str] = mapped_column(String(400))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    language: Mapped[str] = mapped_column(String(5))
    consent_form: Mapped[str] = mapped_column(String(60))
    transcription_status: Mapped[str] = mapped_column(String(20), default="not_started")
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    speaker_group: Mapped[str | None] = mapped_column(String(60), nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delete_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserPreference(Base):
    """Small per-user settings kept on the server, e.g. a dismissed notice."""

    __tablename__ = "user_preferences"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    recording_ids: Mapped[list] = mapped_column(JSON, default=list)
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BenchmarkResult(Base):
    __tablename__ = "benchmark_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"))
    model: Mapped[str] = mapped_column(String(100))
    language: Mapped[str] = mapped_column(String(5))
    speaker_group: Mapped[str] = mapped_column(String(60))
    wer: Mapped[float] = mapped_column(Float)
    utterances: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PhoneNumber(Base):
    __tablename__ = "phone_numbers"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    e164: Mapped[str] = mapped_column(String(20), unique=True)
    label: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RetellCall(Base):
    """Links a Retell AI call to its Tumi call. Receptionist mode only."""

    __tablename__ = "retell_calls"
    retell_call_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id"), unique=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)
    # Kept only while the call is live, to recognise the caller. Cleared when it ends.
    from_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    turn_ids: Mapped[list] = mapped_column(JSON, default=list)  # transcript index -> Turn.id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ServiceDeskRow(Base):
    """State of the mock service-business system (customers, bookings), per company."""

    __tablename__ = "service_desks"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- engine and sessions --------------------------------------------------------

class Database:
    def __init__(self, url: str):
        kwargs: dict[str, Any] = {"future": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine: Engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def _fk_on(dbapi_conn, _rec):  # pragma: no cover - driver hook
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")  # safe with WAL; far fewer disk syncs
                cur.close()
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    def session(self) -> Iterator[Session]:
        db = self.SessionLocal()
        try:
            yield db
        finally:
            db.close()


def short_id(db: Session, model: type[Base], prefix: str) -> str:
    """IDs staff can read aloud: CALL-7F3A, PRM-09BC, TCK-11D2."""
    for length in (4, 4, 4, 6, 6, 8):
        candidate = f"{prefix}-{secrets.token_hex(length // 2 + length % 2)[:length].upper()}"
        if db.scalar(select(model).where(model.id == candidate)) is None:  # type: ignore[attr-defined]
            return candidate
    raise RuntimeError("Could not allocate an id")

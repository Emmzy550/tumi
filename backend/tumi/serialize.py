"""JSON shapes sent to the web app. Secrets and raw phone numbers never appear."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .db import AuditEvent, Call, LineOverrideRow, PromiseToPay, Recording, Ticket, Turn, UploadedRecording, User


def iso(value: datetime | date | None) -> str | None:
    return value.isoformat() if value else None


def call_summary(call: Call, staff_name: str | None = None) -> dict[str, Any]:
    return {
        "id": call.id,
        "channel": call.channel,
        "is_mock": call.is_mock,
        "status": call.status,
        "step": call.step,
        "language": call.language,
        "caller_ref": call.caller_ref,
        "account_no": call.account_no,
        "started_at": iso(call.started_at),
        "ended_at": iso(call.ended_at),
        "outcome": call.outcome,
        "end_reason": call.end_reason,
        "handover_reason": call.handover_reason,
        "handover_summary": call.handover_summary,
        "handover_at": iso(call.handover_at),
        "taken_over_by": call.taken_over_by,
        "taken_over_by_name": staff_name,
        "taken_over_at": iso(call.taken_over_at),
        "misunderstandings": call.misunderstandings,
        "turn_count": call.turn_count,
    }


def turn_dict(t: Turn) -> dict[str, Any]:
    return {
        "id": t.id, "seq": t.seq, "speaker": t.speaker, "lang": t.lang, "text": t.text, "gloss": t.gloss,
        "confidence": t.confidence, "typed": t.typed, "line_key": t.line_key,
        "review_status": t.review_status, "step": t.step, "staff_name": t.staff_name, "at": iso(t.at),
    }


def audit_dict(e: AuditEvent) -> dict[str, Any]:
    return {
        "id": e.id, "at": iso(e.at), "kind": e.kind, "actor_type": e.actor_type, "actor_name": e.actor_name,
        "call_id": e.call_id, "op": e.op, "allowed": e.allowed, "summary": e.summary, "details": e.details,
    }


def promise_dict(p: PromiseToPay) -> dict[str, Any]:
    return {
        "id": p.id, "call_id": p.call_id, "account_no": p.account_no, "amount": p.amount,
        "due_date": iso(p.due_date), "crm_ref": p.crm_ref, "status": p.status,
        "status_evidence": p.status_evidence, "status_set_at": iso(p.status_set_at),
        "is_mock": p.is_mock, "created_at": iso(p.created_at),
    }


def ticket_dict(t: Ticket, owner: User | None = None) -> dict[str, Any]:
    return {
        "id": t.id, "call_id": t.call_id, "kind": t.kind, "account_no": t.account_no, "summary": t.summary,
        "crm_ref": t.crm_ref, "status": t.status, "owner_id": t.owner_id,
        "owner_name": owner.name if owner else None, "is_mock": t.is_mock,
        "created_at": iso(t.created_at), "updated_at": iso(t.updated_at),
        "resolved_at": iso(t.resolved_at), "resolved_by": t.resolved_by,
    }


def user_dict(u: User) -> dict[str, Any]:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "active": u.active,
            "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at)}


def recording_dict(r: Recording) -> dict[str, Any]:
    return {
        "id": r.id, "source": "call", "call_id": r.call_id, "filename": None, "duration_ms": r.duration_ms,
        "language": r.language, "consent": r.consent, "consent_form": None,
        "transcription_status": r.transcription_status, "transcript": r.transcript,
        "speaker_group": r.speaker_group, "created_at": iso(r.created_at), "delete_after": iso(r.delete_after),
        "audio_url": f"/api/calls/{r.call_id}/audio",
    }


def upload_dict(u: UploadedRecording) -> dict[str, Any]:
    return {
        "id": u.id, "source": "upload", "call_id": None, "filename": u.filename, "duration_ms": u.duration_ms,
        "language": u.language, "consent": "consent_form", "consent_form": u.consent_form,
        "transcription_status": u.transcription_status, "transcript": u.transcript,
        "speaker_group": u.speaker_group, "created_at": iso(u.created_at), "delete_after": iso(u.delete_after),
        "audio_url": f"/api/training/uploads/{u.id}/audio", "uploaded_by": u.uploaded_by,
    }


def override_dict(o: LineOverrideRow | None) -> dict[str, Any] | None:
    if o is None:
        return None
    return {"text": o.text, "status": o.status, "has_recording": bool(o.recording_path),
            "recording_by": o.recording_by, "reviewed_by": o.reviewed_by, "updated_by": o.updated_by,
            "updated_at": iso(o.updated_at)}

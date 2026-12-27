"""Conversation editor (lines, native review, recordings, flow) and Data and training."""

from __future__ import annotations

import re
import string
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..benchmark import aggregate
from ..calls import record_audit
from ..db import (
    BenchmarkResult, Company, DatasetVersion, LineOverrideRow, Recording, UploadedRecording, User, new_id, short_id, utcnow,
)
from ..dialogue import FLOW_EDGES, FLOW_NODES, STEPS
from ..prompts import LANGUAGES, LINES, LINES_BY_KEY, LOCAL_LANGUAGES, REVIEW_DRAFT, REVIEW_RECORDED, REVIEW_REVIEWED
from ..serialize import iso, override_dict, recording_dict, upload_dict
from .deps import current_user, get_db, require, scoped, scoped_get, state

router = APIRouter(prefix="/api")

AUDIO_TYPES = {"audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav", "audio/mpeg": ".mp3",
               "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/ogg": ".ogg", "audio/webm": ".webm"}
MAX_AUDIO_BYTES = 5 * 1024 * 1024


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def _overrides(db: Session, user: User) -> dict[tuple[str, str], LineOverrideRow]:
    rows = db.scalars(scoped(select(LineOverrideRow), LineOverrideRow, user)).all()
    return {(r.key, r.lang): r for r in rows}


def _line_state(line, lang: str, ov: LineOverrideRow | None) -> dict:
    default = line.ny if lang == "ny" else None
    text = ov.text if ov is not None else default
    return {
        "text": text, "default_text": default, "edited": ov is not None and ov.text != default,
        "status": (ov.status if ov is not None else (REVIEW_DRAFT if text else None)),
        **({k: v for k, v in (override_dict(ov) or {}).items() if k not in ("text", "status")}),
    }


@router.get("/conversation/lines")
def lines(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ovs = _overrides(db, user)
    items = []
    counts = {lang: {"draft": 0, "reviewed": 0, "recorded": 0, "missing": 0} for lang in LOCAL_LANGUAGES}
    for line in LINES:
        langs = {}
        for lang in LOCAL_LANGUAGES:
            st = _line_state(line, lang, ovs.get((line.key, lang)))
            langs[lang] = st
            counts[lang][st["status"] or "missing"] += 1
        items.append({"key": line.key, "step": line.step, "step_label": STEPS[line.step], "note": line.note,
                      "placeholders": sorted(line.placeholders()), "en": line.en, "langs": langs})
    return {"languages": [{"id": k, "label": LANGUAGES[k]} for k in LOCAL_LANGUAGES], "items": items, "counts": counts}


def _line_and_lang(key: str, lang: str):
    line = LINES_BY_KEY.get(key)
    if line is None or lang not in LOCAL_LANGUAGES:
        raise HTTPException(status_code=404, detail="Line not found.")
    return line


def _get_or_create(db: Session, user: User, line, lang: str) -> LineOverrideRow:
    ov = db.scalar(scoped(select(LineOverrideRow), LineOverrideRow, user)
                   .where(LineOverrideRow.key == line.key, LineOverrideRow.lang == lang))
    if ov is None:
        if lang != "ny":
            raise HTTPException(status_code=409, detail="Write this line before reviewing it.")
        ov = LineOverrideRow(company_id=user.company_id, key=line.key, lang=lang, text=line.ny, status=REVIEW_DRAFT)
        db.add(ov)
        db.flush()
    return ov


class LineTextIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.put("/conversation/lines/{key}/{lang}")
def edit_line(key: str, lang: str, body: LineTextIn, user: User = Depends(require("lines.edit")),
              db: Session = Depends(get_db)):
    line = _line_and_lang(key, lang)
    text = " ".join(body.text.split())
    try:
        found = _placeholders(text)
    except ValueError:
        raise HTTPException(status_code=422, detail="Check the braces: placeholders look like {amount}.")
    expected = line.placeholders()
    if found != expected:
        need = ", ".join("{" + p + "}" for p in sorted(expected)) or "no placeholders"
        raise HTTPException(status_code=422, detail=f"Keep exactly these placeholders: {need}.")
    ov = db.scalar(scoped(select(LineOverrideRow), LineOverrideRow, user)
                   .where(LineOverrideRow.key == key, LineOverrideRow.lang == lang))
    if ov is None:
        ov = LineOverrideRow(company_id=user.company_id, key=key, lang=lang, text=text)
        db.add(ov)
    elif ov.text == text:
        return {"ok": True, "changed": False}
    old_recording = ov.recording_path
    ov.text, ov.status, ov.updated_by, ov.updated_at = text, REVIEW_DRAFT, user.name, utcnow()
    ov.reviewed_by = None
    ov.recording_path = None
    ov.recording_by = None
    if old_recording:
        Path(old_recording).unlink(missing_ok=True)
    record_audit(db, user.company_id, kind="line_edit", op="line_edited", actor=user,
                 summary=f"{user.name} edited the {LANGUAGES[lang]} line “{key}”. It is a draft until reviewed.",
                 details={"key": key, "lang": lang})
    db.commit()
    return {"ok": True, "changed": True}


class LineStatusIn(BaseModel):
    status: str


@router.post("/conversation/lines/{key}/{lang}/status")
def set_line_status(key: str, lang: str, body: LineStatusIn, user: User = Depends(require("lines.edit")),
                    db: Session = Depends(get_db)):
    line = _line_and_lang(key, lang)
    if body.status not in (REVIEW_DRAFT, REVIEW_REVIEWED):
        raise HTTPException(status_code=422, detail="A line becomes Recorded when a recording is uploaded.")
    ov = _get_or_create(db, user, line, lang)
    ov.status = body.status
    ov.reviewed_by = user.name if body.status == REVIEW_REVIEWED else None
    if body.status == REVIEW_DRAFT and ov.recording_path:
        Path(ov.recording_path).unlink(missing_ok=True)
        ov.recording_path = None
        ov.recording_by = None
    ov.updated_at = utcnow()
    word = "marked as reviewed by a native speaker" if body.status == REVIEW_REVIEWED else "returned to draft"
    record_audit(db, user.company_id, kind="line_review", op=f"line_{body.status}", actor=user,
                 summary=f"{user.name} {word}: {LANGUAGES[lang]} line “{key}”.", details={"key": key, "lang": lang})
    db.commit()
    return {"ok": True}


@router.post("/conversation/lines/{key}/{lang}/recording")
async def upload_recording(key: str, lang: str, request: Request, file: UploadFile = File(...),
                           user: User = Depends(require("lines.edit")), db: Session = Depends(get_db)):
    line = _line_and_lang(key, lang)
    ov = _get_or_create(db, user, line, lang)
    if ov.status not in (REVIEW_REVIEWED, REVIEW_RECORDED):
        raise HTTPException(status_code=409, detail="Mark the line reviewed before uploading a recording.")
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    ext = AUDIO_TYPES.get(content_type)
    if ext is None:
        raise HTTPException(status_code=415, detail="Upload a WAV, MP3, M4A, OGG or WebM audio file.")
    data = await file.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Recordings must be 5 MB or smaller.")
    if not data:
        raise HTTPException(status_code=422, detail="The file is empty.")
    folder = state(request).settings.data_dir / "line_recordings" / user.company_id
    folder.mkdir(parents=True, exist_ok=True)
    safe_key = re.sub(r"[^a-z0-9_]", "", key)
    path = folder / f"{safe_key}_{lang}{ext}"
    if ov.recording_path and ov.recording_path != str(path):
        Path(ov.recording_path).unlink(missing_ok=True)
    path.write_bytes(data)
    ov.recording_path = str(path)
    ov.recording_by = user.name
    ov.status = REVIEW_RECORDED
    ov.updated_at = utcnow()
    record_audit(db, user.company_id, kind="line_review", op="line_recorded", actor=user,
                 summary=f"{user.name} uploaded a native-speaker recording for the {LANGUAGES[lang]} line “{key}”.",
                 details={"key": key, "lang": lang, "bytes": len(data)})
    db.commit()
    return {"ok": True}


@router.get("/conversation/lines/{key}/{lang}/recording")
def get_line_recording(key: str, lang: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _line_and_lang(key, lang)
    ov = db.scalar(scoped(select(LineOverrideRow), LineOverrideRow, user)
                   .where(LineOverrideRow.key == key, LineOverrideRow.lang == lang))
    if ov is None or not ov.recording_path or not Path(ov.recording_path).exists():
        raise HTTPException(status_code=404, detail="No recording for this line.")
    ext = Path(ov.recording_path).suffix
    media = next((t for t, e in AUDIO_TYPES.items() if e == ext), "application/octet-stream")
    return FileResponse(ov.recording_path, media_type=media)


@router.get("/conversation/flow")
def flow(user: User = Depends(current_user)):
    by_step: dict[str, list[str]] = {}
    for line in LINES:
        by_step.setdefault(line.step, []).append(line.key)
    return {"nodes": [{**n, "label": STEPS[n["id"]], "lines": by_step.get(n["id"], [])} for n in FLOW_NODES],
            "edges": [{"from": a, "to": b, "label": label} for a, b, label in FLOW_EDGES]}


# --- Data and training ----------------------------------------------------------------------

def _usable(r: Recording | UploadedRecording) -> bool:
    """Usable for training: consent recorded and a human-reviewed transcript."""
    consent_ok = isinstance(r, UploadedRecording) or r.consent == "notice_given"
    return consent_ok and r.transcription_status == "human_reviewed"


def _all_recordings(db: Session, user: User) -> list[Recording | UploadedRecording]:
    calls = db.scalars(scoped(select(Recording), Recording, user)).all()
    uploads = db.scalars(scoped(select(UploadedRecording), UploadedRecording, user)).all()
    return sorted([*calls, *uploads], key=lambda r: r.created_at, reverse=True)


def _as_dict(r: Recording | UploadedRecording) -> dict:
    return upload_dict(r) if isinstance(r, UploadedRecording) else recording_dict(r)


@router.get("/training/summary")
def training_summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    recs = _all_recordings(db, user)
    by_status: dict[str, int] = {"not_started": 0, "machine_draft": 0, "human_reviewed": 0}
    by_consent: dict[str, int] = {"notice_given": 0, "declined": 0, "consent_form": 0}
    for r in recs:
        by_status[r.transcription_status] = by_status.get(r.transcription_status, 0) + 1
        consent = "consent_form" if isinstance(r, UploadedRecording) else r.consent
        by_consent[consent] = by_consent.get(consent, 0) + 1
    datasets = db.scalar(scoped(select(func.count()).select_from(DatasetVersion), DatasetVersion, user)) or 0
    benches = db.scalar(scoped(select(func.count()).select_from(BenchmarkResult), BenchmarkResult, user)) or 0
    return {"recordings": len(recs), "minutes": round(sum(r.duration_ms or 0 for r in recs) / 60000, 1),
            "by_transcription": by_status, "by_consent": by_consent, "datasets": datasets, "benchmarks": benches,
            "usable": sum(1 for r in recs if _usable(r))}


@router.get("/training/recordings")
def training_recordings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"items": [_as_dict(r) for r in _all_recordings(db, user)]}


# Uploads: WAV, MP3, M4A or OGG, checked by extension and by the file's first bytes.
UPLOAD_EXTS = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UPLOAD_FILES = 20


def _looks_like(ext: str, head: bytes) -> bool:
    if ext == ".wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if ext == ".mp3":
        return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
    if ext == ".m4a":
        return head[4:8] == b"ftyp"
    if ext == ".ogg":
        return head[:4] == b"OggS"
    return False


def _wav_duration_ms(path: Path) -> int | None:
    import wave
    try:
        with wave.open(str(path), "rb") as w:
            return int(w.getnframes() * 1000 / w.getframerate())
    except (wave.Error, EOFError, ZeroDivisionError, OSError):
        return None


@router.post("/training/uploads")
async def upload_recordings(request: Request, files: list[UploadFile] = File(...), consent_form: str = Form(...),
                            language: str = Form("ny"), user: User = Depends(require("training.edit")),
                            db: Session = Depends(get_db)):
    form_no = " ".join(consent_form.split())
    if not form_no:
        raise HTTPException(status_code=422, detail="Enter the consent form number for this batch.")
    if len(form_no) > 60:
        raise HTTPException(status_code=422, detail="Keep the consent form number to 60 characters or fewer.")
    if language not in LANGUAGES:
        raise HTTPException(status_code=422, detail="Choose a language.")
    if not files or len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=422, detail=f"Choose between 1 and {MAX_UPLOAD_FILES} files.")

    # Check every file before saving any, so a batch is stored whole or not at all.
    checked: list[tuple[str, str, bytes]] = []
    for f in files:
        name = Path(f.filename or "recording").name[:255]
        ext = Path(name).suffix.lower()
        if ext not in UPLOAD_EXTS:
            raise HTTPException(status_code=415, detail=f"{name}: upload WAV, MP3, M4A or OGG files only.")
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{name}: files must be 50 MB or smaller.")
        if not _looks_like(ext, data[:12]):
            raise HTTPException(status_code=415, detail=f"{name}: this doesn't look like a {ext[1:].upper()} audio file.")
        checked.append((name, ext, data))

    st = state(request)
    company = db.get(Company, user.company_id)
    batch = new_id()
    folder = st.settings.data_dir / "uploads" / user.company_id / batch
    folder.mkdir(parents=True, exist_ok=True)
    now = utcnow()
    saved = []
    for name, ext, data in checked:
        rec_id = short_id(db, UploadedRecording, "UPL")
        path = folder / f"{rec_id}{ext}"
        path.write_bytes(data)
        rec = UploadedRecording(
            id=rec_id, company_id=user.company_id, batch_id=batch, path=str(path), filename=name,
            content_type=UPLOAD_EXTS[ext], size_bytes=len(data), duration_ms=_wav_duration_ms(path) if ext == ".wav" else None,
            language=language, consent_form=form_no, uploaded_by=user.name, created_at=now,
            delete_after=now + timedelta(days=company.retention_days if company else 90),
        )
        db.add(rec)
        db.flush()
        saved.append(rec)
    record_audit(db, user.company_id, kind="data", op="recordings_uploaded", actor=user,
                 summary=f"{user.name} uploaded {len(saved)} recording{'s' if len(saved) != 1 else ''} "
                         f"under consent form {form_no}.",
                 details={"batch_id": batch, "count": len(saved), "consent_form": form_no})
    db.commit()
    return {"batch_id": batch, "items": [upload_dict(r) for r in saved]}


@router.get("/training/uploads/{rec_id}/audio")
def upload_audio(rec_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rec = scoped_get(db, UploadedRecording, rec_id, user, "Recording")
    if not Path(rec.path).exists():
        raise HTTPException(status_code=404, detail="The audio file is no longer stored.")
    return FileResponse(rec.path, media_type=rec.content_type, filename=rec.filename)


class RecordingPatch(BaseModel):
    transcript: str | None = Field(default=None, max_length=5000)
    transcription_status: str | None = None
    speaker_group: str | None = Field(default=None, max_length=60)


@router.patch("/training/recordings/{rec_id}")
def patch_recording(rec_id: str, body: RecordingPatch, user: User = Depends(require("training.edit")),
                    db: Session = Depends(get_db)):
    model = UploadedRecording if rec_id.startswith("UPL-") else Recording
    rec = scoped_get(db, model, rec_id, user, "Recording")
    if isinstance(rec, Recording) and rec.consent == "declined":
        raise HTTPException(status_code=409, detail="The caller declined recording, so it is not used for training.")
    if body.transcription_status is not None:
        if body.transcription_status not in ("not_started", "machine_draft", "human_reviewed"):
            raise HTTPException(status_code=422, detail="Unknown transcription status.")
        if body.transcription_status == "human_reviewed" and not (body.transcript or rec.transcript):
            raise HTTPException(status_code=422, detail="Add the transcript before marking it reviewed.")
        rec.transcription_status = body.transcription_status
    if body.transcript is not None:
        rec.transcript = body.transcript.strip() or None
    if body.speaker_group is not None:
        rec.speaker_group = body.speaker_group.strip() or None
    record_audit(db, user.company_id, kind="data", op="recording_updated", actor=user,
                 call_id=getattr(rec, "call_id", None),
                 summary=f"{user.name} updated the transcript of {rec.id} ({rec.transcription_status.replace('_', ' ')}).")
    db.commit()
    return _as_dict(rec)


@router.get("/training/datasets")
def datasets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(scoped(select(DatasetVersion), DatasetVersion, user).order_by(DatasetVersion.created_at.desc())).all()
    return {"items": [{"id": d.id, "name": d.name, "counts": d.counts, "size": len(d.recording_ids),
                       "notes": d.notes, "created_by": d.created_by, "created_at": iso(d.created_at)} for d in rows]}


class DatasetIn(BaseModel):
    notes: str | None = Field(default=None, max_length=500)


@router.post("/training/datasets")
def create_dataset(body: DatasetIn, user: User = Depends(require("training.datasets")), db: Session = Depends(get_db)):
    recs = [r for r in _all_recordings(db, user) if _usable(r)]
    if not recs:
        raise HTTPException(status_code=409, detail="No recordings are ready. A recording needs consent and a reviewed transcript.")
    n = (db.scalar(scoped(select(func.count()).select_from(DatasetVersion), DatasetVersion, user)) or 0) + 1
    counts: dict[str, int] = {}
    for r in recs:
        counts[r.language] = counts.get(r.language, 0) + 1
    d = DatasetVersion(company_id=user.company_id, name=f"v{n}", recording_ids=[r.id for r in recs], counts=counts,
                       notes=body.notes, created_by=user.name)
    db.add(d)
    record_audit(db, user.company_id, kind="data", op="dataset_created", actor=user,
                 summary=f"{user.name} created dataset {d.name} from {len(recs)} recordings.")
    db.commit()
    return {"id": d.id, "name": d.name}


@router.get("/training/benchmarks")
def benchmarks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(scoped(select(BenchmarkResult), BenchmarkResult, user).order_by(BenchmarkResult.created_at.desc())).all()
    names = {d.id: d.name for d in db.scalars(scoped(select(DatasetVersion), DatasetVersion, user)).all()}
    return {"items": [{"id": b.id, "dataset": names.get(b.dataset_version_id), "model": b.model, "language": b.language,
                       "speaker_group": b.speaker_group, "wer": b.wer, "utterances": b.utterances,
                       "created_by": b.created_by, "created_at": iso(b.created_at)} for b in rows]}


class BenchRow(BaseModel):
    language: str = Field(max_length=5)
    speaker_group: str = Field(default="all", max_length=60)
    reference: str = Field(max_length=5000)
    hypothesis: str = Field(max_length=5000)


class BenchIn(BaseModel):
    dataset_version_id: str
    model: str = Field(min_length=1, max_length=100)
    rows: list[BenchRow] = Field(min_length=1, max_length=20000)


@router.post("/training/benchmarks")
def add_benchmark(body: BenchIn, user: User = Depends(require("training.datasets")), db: Session = Depends(get_db)):
    scoped_get(db, DatasetVersion, body.dataset_version_id, user, "Dataset version")
    results = aggregate([r.model_dump() for r in body.rows])
    for r in results:
        db.add(BenchmarkResult(company_id=user.company_id, dataset_version_id=body.dataset_version_id, model=body.model,
                               language=r.language, speaker_group=r.speaker_group, wer=r.wer,
                               utterances=r.utterances, created_by=user.name))
    record_audit(db, user.company_id, kind="data", op="benchmark_added", actor=user,
                 summary=f"{user.name} added benchmark results for {body.model} ({len(body.rows)} utterances).")
    db.commit()
    return {"groups": [r.__dict__ for r in results]}

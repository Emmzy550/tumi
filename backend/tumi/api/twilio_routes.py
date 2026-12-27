"""Phone calls through Twilio: the voice webhook and the Media Streams socket."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select

from .. import audio
from ..calls import CallStateError
from ..db import Call, Company, PhoneNumber, Recording, short_id, utcnow
from ..session import CallSession
from ..speech import SpeechNotConnected, Transcript, make_speech
from ..telephony import twilio
from .deps import state

router = APIRouter(prefix="/twilio")

XML = "application/xml"


def _public_url(request_url: str, base: str | None, path: str) -> str:
    return (base.rstrip("/") + path) if base else request_url


@router.post("/voice")
async def voice(request: Request):
    st = state(request)
    form = dict((await request.form()).items())
    if not st.settings.twilio_configured:
        return Response(twilio.twiml_say_and_hangup("This line is not connected yet."), media_type=XML, status_code=503)
    url = _public_url(str(request.url), st.settings.public_base_url, "/twilio/voice")
    if not twilio.validate_signature(st.settings.twilio_auth_token or "", url,
                                     {k: str(v) for k, v in form.items()}, request.headers.get("X-Twilio-Signature")):
        return Response("Invalid signature", status_code=403)
    if st.settings.is_mock:
        return Response(twilio.twiml_say_and_hangup("Tumi is running in mock mode and cannot take phone calls."),
                        media_type=XML)
    db = st.db.SessionLocal()
    try:
        number = db.scalar(select(PhoneNumber).where(PhoneNumber.e164 == str(form.get("To", ""))))
    finally:
        db.close()
    if number is None:
        return Response(twilio.twiml_say_and_hangup("This number is not set up."), media_type=XML)
    base = st.settings.public_base_url or str(request.base_url).rstrip("/")
    ws_url = base.replace("https://", "wss://").replace("http://", "ws://") + "/twilio/stream"
    xml = twilio.twiml_connect_stream(ws_url, {"company": number.company_id, "from": str(form.get("From", ""))})
    return Response(xml, media_type=XML)


@router.websocket("/stream")
async def stream(ws: WebSocket):
    st = ws.app.state.tumi
    if not st.settings.twilio_configured or st.settings.is_mock:
        await ws.close(code=4403)
        return
    base = st.settings.public_base_url
    if base:
        url = base.replace("https://", "wss://").replace("http://", "ws://") + "/twilio/stream"
        if not twilio.validate_signature(st.settings.twilio_auth_token or "", url, {}, ws.headers.get("x-twilio-signature")):
            await ws.close(code=4403)
            return
    await ws.accept()
    try:
        stt, tts = make_speech(st.settings.mode)
    except SpeechNotConnected:
        await ws.close(code=1011)
        return

    db = st.db.SessionLocal()
    stream_sid: str | None = None
    call: Call | None = None
    company: Company | None = None
    session: CallSession | None = None
    heard: list[Transcript] = []
    try:
        while True:
            event = twilio.parse_message(await ws.receive_text())
            if event.kind == "start":
                stream_sid = event.stream_sid
                company = db.get(Company, event.params.get("company", ""))
                if company is None:
                    break
                call, rt = await run_in_threadpool(
                    st.calls.start_call, db, company, channel="phone",
                    caller_phone=event.params.get("from"), twilio_call_sid=event.call_sid)
                session = CallSession(rt.dialogue, stt, tts, on_caller_turn=heard.append, paused=True)
                rt.session = session
                await _send_lines(ws, stream_sid, tts, rt.last_spoken, session)
            elif event.kind == "media" and session is not None and call is not None and company is not None:
                outbound = await run_in_threadpool(session.feed_mulaw, event.payload)
                for out in outbound:
                    if out.kind == "clear":
                        await ws.send_text(twilio.clear_message(stream_sid or ""))
                while heard:
                    t = heard.pop(0)
                    try:
                        await run_in_threadpool(st.calls.caller_turn, db, company, call, t.text or "",
                                                confidence=t.confidence, typed=False,
                                                answer=call.status == "active")
                    except CallStateError:
                        continue
                    rt = st.calls.runtimes.get(call.id)
                    if rt is not None and call.status == "active":
                        await _send_lines(ws, stream_sid, tts, rt.last_spoken, session)
                        rt.last_spoken = []
                    elif call.status == "ended":
                        await asyncio.sleep(0)
            elif event.kind == "mark" and session is not None:
                session.playback_finished()
            elif event.kind == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        if call is not None and company is not None:
            if call.status != "ended":
                st.calls.end_call(db, company, call, reason="Caller hung up")
            if session is not None and session.recording:
                _save_recording(st, db, company, call, bytes(session.recording))
        db.close()


async def _send_lines(ws: WebSocket, stream_sid: str | None, tts, lines, session: CallSession) -> None:
    if not stream_sid:
        return
    for i, line in enumerate(lines):
        pcm = await run_in_threadpool(tts.synthesize, line.text, line.lang)
        mulaw = audio.pcm16_to_mulaw(pcm)
        for start in range(0, len(mulaw), 8000):
            await ws.send_text(twilio.media_message(stream_sid, mulaw[start:start + 8000]))
        await ws.send_text(twilio.mark_message(stream_sid, f"line-{i}"))
    session.agent_speaking = bool(lines)


def _save_recording(st, db, company: Company, call: Call, pcm16: bytes) -> None:
    folder: Path = st.settings.data_dir / "recordings" / company.id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{call.id}.wav"
    path.write_bytes(audio.wav_bytes(pcm16))
    now = utcnow()
    db.add(Recording(id=short_id(db, Recording, "REC"), company_id=company.id, call_id=call.id, path=str(path),
                     duration_ms=len(pcm16) // 2 * 1000 // audio.SAMPLE_RATE, language=call.language,
                     consent="notice_given", created_at=now, delete_after=now + timedelta(days=company.retention_days)))
    db.commit()

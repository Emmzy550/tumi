"""Receptionist mode: Retell AI's webhook and custom-function endpoints.

Both are signed by Retell with the account's API key and checked against the
raw request body. Without RETELL_API_KEY on the server they answer 503: a
phone line is never treated as connected when it is not.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ..receptionist import retell, service
from .deps import AppState, state

router = APIRouter(prefix="/retell")


async def _signed_json(request: Request, st: AppState) -> dict[str, Any] | Response:
    if not st.settings.retell_configured:
        return JSONResponse({"detail": "Retell is not connected. Set RETELL_API_KEY on the server."}, status_code=503)
    raw = (await request.body()).decode("utf-8", errors="replace")
    if not retell.verify(raw, st.settings.retell_api_key or "", request.headers.get("x-retell-signature")):
        return JSONResponse({"detail": "Invalid signature."}, status_code=401)
    try:
        body = json.loads(raw)
    except ValueError:
        return JSONResponse({"detail": "Body must be JSON."}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"detail": "Body must be a JSON object."}, status_code=400)
    return body


def _in_session(st: AppState, fn, *args):
    db = st.db.SessionLocal()
    try:
        return fn(db, st, *args)
    finally:
        db.close()


@router.post("/webhook")
async def webhook(request: Request):
    st = state(request)
    body = await _signed_json(request, st)
    if isinstance(body, Response):
        return body
    call = body.get("call")
    if isinstance(call, dict):
        await run_in_threadpool(_in_session, st, service.handle_event, str(body.get("event") or ""), call)
    return Response(status_code=204)


@router.post("/functions/{name}")
async def function(name: str, request: Request):
    st = state(request)
    body = await _signed_json(request, st)
    if isinstance(body, Response):
        return body
    call = body.get("call")
    if not isinstance(call, dict):
        return JSONResponse({"ok": False, "error": "Turn off 'Payload: args only' for this function in Retell."})
    args = body.get("args") if isinstance(body.get("args"), dict) else {}
    result = await run_in_threadpool(_in_session, st, service.run_function, name, args, call)
    return JSONResponse(result)

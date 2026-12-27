"""Twilio adapter: voice webhook TwiML, Media Streams messages, signatures.

Protocol reference: Twilio Media Streams (bidirectional) over WebSocket.
Inbound messages: connected, start, media, mark, dtmf, stop. Outbound:
media (base64 mu-law 8 kHz), mark, clear.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import httpx


def twiml_connect_stream(ws_url: str, params: dict[str, str] | None = None) -> str:
    param_xml = "".join(
        f"<Parameter name={quoteattr(k)} value={quoteattr(v)} />" for k, v in (params or {}).items()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<Response><Connect><Stream url={quoteattr(ws_url)}>{param_xml}</Stream></Connect></Response>"
    )


def twiml_say_and_hangup(text: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{escape(text)}</Say><Hangup/></Response>'


def twiml_dial(number: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Dial>{escape(number)}</Dial></Response>'


def compute_signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    data = url + "".join(k + params[k] for k in sorted(params))
    digest = hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def validate_signature(auth_token: str, url: str, params: dict[str, str], signature: str | None) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(compute_signature(auth_token, url, params), signature)


@dataclass
class StreamEvent:
    kind: str
    stream_sid: str | None = None
    call_sid: str | None = None
    payload: bytes = b""
    mark: str | None = None
    digit: str | None = None
    params: dict[str, str] = field(default_factory=dict)


def parse_message(raw: str | bytes) -> StreamEvent:
    msg: dict[str, Any] = json.loads(raw)
    kind = msg.get("event", "unknown")
    if kind == "start":
        start = msg.get("start", {})
        return StreamEvent("start", stream_sid=start.get("streamSid") or msg.get("streamSid"),
                           call_sid=start.get("callSid"), params=dict(start.get("customParameters") or {}))
    if kind == "media":
        media = msg.get("media", {})
        if media.get("track", "inbound") != "inbound":
            return StreamEvent("ignored", stream_sid=msg.get("streamSid"))
        return StreamEvent("media", stream_sid=msg.get("streamSid"), payload=base64.b64decode(media.get("payload", "")))
    if kind == "mark":
        return StreamEvent("mark", stream_sid=msg.get("streamSid"), mark=msg.get("mark", {}).get("name"))
    if kind == "dtmf":
        return StreamEvent("dtmf", stream_sid=msg.get("streamSid"), digit=msg.get("dtmf", {}).get("digit"))
    if kind in ("connected", "stop"):
        return StreamEvent(kind, stream_sid=msg.get("streamSid"))
    return StreamEvent("unknown")


def media_message(stream_sid: str, mulaw: bytes) -> str:
    return json.dumps({"event": "media", "streamSid": stream_sid,
                       "media": {"payload": base64.b64encode(mulaw).decode()}})


def mark_message(stream_sid: str, name: str) -> str:
    return json.dumps({"event": "mark", "streamSid": stream_sid, "mark": {"name": name}})


def clear_message(stream_sid: str) -> str:
    return json.dumps({"event": "clear", "streamSid": stream_sid})


class TwilioClient:
    """Minimal REST client. Credentials come from the server environment only."""

    API = "https://api.twilio.com/2010-04-01"

    def __init__(self, account_sid: str, auth_token: str, timeout: float = 6.0):
        self._sid = account_sid
        self._auth = (account_sid, auth_token)
        self._timeout = timeout

    def check(self) -> dict[str, Any]:  # pragma: no cover - network
        r = httpx.get(f"{self.API}/Accounts/{self._sid}.json", auth=self._auth, timeout=self._timeout)
        r.raise_for_status()
        data = r.json()
        return {"status": data.get("status"), "friendly_name": data.get("friendly_name")}

    def transfer(self, call_sid: str, to_number: str) -> None:  # pragma: no cover - network
        r = httpx.post(f"{self.API}/Accounts/{self._sid}/Calls/{call_sid}.json", auth=self._auth,
                       data={"Twiml": twiml_dial(to_number)}, timeout=self._timeout)
        r.raise_for_status()

    def hangup(self, call_sid: str) -> None:  # pragma: no cover - network
        r = httpx.post(f"{self.API}/Accounts/{self._sid}/Calls/{call_sid}.json", auth=self._auth,
                       data={"Status": "completed"}, timeout=self._timeout)
        r.raise_for_status()

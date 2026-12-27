"""Real connection checks for Twilio, Google Cloud and the company system.

Results never include credentials. Missing credentials read "Not connected"
with setup steps; nothing is reported as connected without a real check.
"""

from __future__ import annotations

import importlib.util
import os
from datetime import datetime, timezone
from typing import Any

from .config import Settings
from .telephony.twilio import TwilioClient


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_twilio(settings: Settings) -> dict[str, Any]:
    base = {"id": "twilio", "name": "Twilio", "purpose": "Phone numbers and call audio"}
    webhook = (settings.public_base_url or "https://<your-public-host>") + "/twilio/voice"
    steps = [
        "Add TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN to the server environment.",
        "Set TUMI_PUBLIC_URL to the public HTTPS address of this server.",
        f"Point your Twilio number's voice webhook (HTTP POST) to {webhook}.",
        "Add the number under Settings › Phone numbers, then set TUMI_MODE=live and restart.",
    ]
    if not settings.twilio_configured:
        return {**base, "status": "not_connected", "steps": steps, "checked_at": _now()}
    try:
        info = TwilioClient(settings.twilio_account_sid or "", settings.twilio_auth_token or "").check()
    except Exception as exc:  # network or auth failure
        code = getattr(getattr(exc, "response", None), "status_code", None)
        msg = "Twilio rejected the credentials." if code in (401, 403) else "Couldn't reach Twilio from the server."
        return {**base, "status": "error", "message": msg, "steps": steps, "checked_at": _now()}
    return {**base, "status": "connected", "detail": f"Account {info.get('friendly_name') or ''} is {info.get('status')}",
            "webhook": webhook, "checked_at": _now()}


def check_google(settings: Settings) -> dict[str, Any]:
    base = {"id": "google", "name": "Google Cloud Speech", "purpose": "Speech-to-text and text-to-speech"}
    steps = [
        "Create a service account with the Speech-to-Text and Text-to-Speech APIs enabled.",
        "Save its key file on the server and set GOOGLE_APPLICATION_CREDENTIALS to its path.",
        "Install the client libraries: pip install -r requirements-live.txt",
        "Optionally set TUMI_STT_LANGUAGE, TUMI_TTS_LANGUAGE and TUMI_TTS_VOICE.",
    ]
    if not settings.google_credentials:
        return {**base, "status": "not_connected", "steps": steps, "checked_at": _now()}
    if not os.path.exists(settings.google_credentials):
        return {**base, "status": "error", "message": "The credentials file was not found on the server.",
                "steps": steps, "checked_at": _now()}
    missing = [m for m in ("google.cloud.speech", "google.cloud.texttospeech")
               if importlib.util.find_spec(m.split(".")[0]) is None or _missing(m)]
    if missing:
        return {**base, "status": "not_connected", "message": "Client libraries are not installed.",
                "steps": steps, "checked_at": _now()}
    try:
        import google.auth  # type: ignore[import-not-found]

        _creds, project = google.auth.default()
    except Exception:
        return {**base, "status": "error", "message": "Google rejected the credentials file.", "steps": steps,
                "checked_at": _now()}
    return {**base, "status": "connected", "detail": f"Project {project or 'unknown'}", "checked_at": _now()}


def _missing(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is None
    except ModuleNotFoundError:
        return True


def check_crm(settings: Settings) -> dict[str, Any]:
    base = {"id": "crm", "name": "Company system", "purpose": "Accounts, payments, codes, promises and faults"}
    if settings.is_mock or not settings.crm_url:
        return {**base, "status": "mock", "detail": "Mock company system with made-up demo accounts.",
                "steps": ["Set TUMI_CRM_URL and TUMI_CRM_TOKEN, and build the adapter for your system in tumi/crm.py."],
                "checked_at": _now()}
    return {**base, "status": "not_connected",
            "message": "The adapter for your company system has not been built yet.",
            "steps": ["Implement HttpCRM in tumi/crm.py for your system's API."], "checked_at": _now()}


def check_retell(settings: Settings) -> dict[str, Any]:
    """Receptionist mode. There is no outbound check: Retell calls Tumi, and every request is signature-checked."""
    base = {"id": "retell", "name": "Retell AI", "purpose": "English phone receptionist (voice and call handling)"}
    public = settings.public_base_url or "https://<your-public-host>"
    steps = [
        "Add RETELL_API_KEY (from the Retell dashboard) to the server environment and restart.",
        "Set TUMI_PUBLIC_URL to the public HTTPS address of this server.",
        f"In Retell, set the agent's webhook URL to {public}/retell/webhook.",
        f"Add the custom functions listed by `python -m tumi.receptionist.tools --base-url {public}`.",
        "Add the Retell phone number under Settings › Phone numbers.",
    ]
    if not settings.retell_configured:
        return {**base, "status": "not_connected", "steps": steps, "checked_at": _now()}
    return {**base, "status": "connected",
            "detail": "API key set. Requests from Retell are accepted only with a valid signature.",
            "webhook": f"{public}/retell/webhook", "checked_at": _now()}


def check_all(settings: Settings) -> list[dict[str, Any]]:
    return [check_twilio(settings), check_google(settings), check_crm(settings), check_retell(settings)]

"""Server settings, read from the environment. Secrets never leave the server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    mode: str
    database_url: str
    data_dir: Path
    cookie_secure: bool
    public_base_url: str | None
    twilio_account_sid: str | None
    twilio_auth_token: str | None
    google_credentials: str | None
    crm_url: str | None
    crm_token: str | None
    session_hours: int
    frontend_dist: Path
    retell_api_key: str | None = None
    retell_default_company: str | None = None
    desk_timezone: str = "America/Chicago"

    @property
    def is_mock(self) -> bool:
        return self.mode != "live"

    @property
    def twilio_configured(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token)

    @property
    def retell_configured(self) -> bool:
        return bool(self.retell_api_key)


def load_dotenv(path: Path = BACKEND_DIR / ".env") -> None:
    """Read KEY=value lines from backend/.env without overriding the real environment."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_settings() -> Settings:
    if "PYTEST_CURRENT_TEST" not in os.environ:
        load_dotenv()
    data_dir = Path(os.environ.get("TUMI_DATA_DIR", BACKEND_DIR / "data"))
    mode = os.environ.get("TUMI_MODE", "mock").strip().lower()
    if mode not in ("mock", "live"):
        mode = "mock"
    return Settings(
        mode=mode,
        database_url=os.environ.get("DATABASE_URL") or f"sqlite:///{(data_dir / 'tumi.db').as_posix()}",
        data_dir=data_dir,
        cookie_secure=os.environ.get("TUMI_COOKIE_SECURE", "0") == "1",
        public_base_url=os.environ.get("TUMI_PUBLIC_URL") or None,
        twilio_account_sid=os.environ.get("TWILIO_ACCOUNT_SID") or None,
        twilio_auth_token=os.environ.get("TWILIO_AUTH_TOKEN") or None,
        google_credentials=os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or None,
        crm_url=os.environ.get("TUMI_CRM_URL") or None,
        crm_token=os.environ.get("TUMI_CRM_TOKEN") or None,
        session_hours=int(os.environ.get("TUMI_SESSION_HOURS", "12")),
        frontend_dist=Path(os.environ.get("TUMI_FRONTEND_DIST", BACKEND_DIR.parent / "frontend" / "dist")),
        retell_api_key=os.environ.get("RETELL_API_KEY") or None,
        retell_default_company=os.environ.get("TUMI_RETELL_DEFAULT_COMPANY") or None,
        desk_timezone=os.environ.get("TUMI_DESK_TIMEZONE") or "America/Chicago",
    )

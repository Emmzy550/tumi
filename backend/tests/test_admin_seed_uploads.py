"""First Admin from the command line, Mock-only demo seeding, sign-in privacy,
per-user preferences and recording uploads."""

from __future__ import annotations

import dataclasses
import io
import wave

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from tumi.app import create_app
from tumi.auth import verify_password
from tumi.config import load_settings
from tumi.create_admin import AdminError, create_admin, main
from tumi.db import Company, Database, User
from tumi.seed import DEMO_ADMIN_EMAIL

from .test_api import PASSWORD, env, login  # noqa: F401  (env is a fixture)


def make_settings(tmp_path, mode):
    return dataclasses.replace(
        load_settings(), mode=mode, database_url=f"sqlite:///{(tmp_path / 'x.db').as_posix()}", data_dir=tmp_path,
        frontend_dist=tmp_path / "none", twilio_account_sid=None, twilio_auth_token=None, google_credentials=None,
    )


# --- create_admin ------------------------------------------------------------------------------

@pytest.fixture
def database(tmp_path):
    d = Database(f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    d.create_all()
    return d


def test_create_admin_stores_a_hash_and_reuses_the_company(database):
    db = database.SessionLocal()
    user = create_admin(db, "  Kafue  Solar ", "Owner@Kafue.zm", "a-strong-password")
    assert user.role == "admin" and user.email == "owner@kafue.zm"
    assert user.password_hash != "a-strong-password" and user.password_hash.startswith("pbkdf2_sha256$")
    assert verify_password("a-strong-password", user.password_hash)
    second = create_admin(db, "Kafue Solar", "ops@kafue.zm", "another-password")
    assert second.company_id == user.company_id
    assert len(db.scalars(select(Company)).all()) == 1
    db.close()


@pytest.mark.parametrize("company,email,password,message", [
    ("", "a@b.zm", "long-enough-pw", "company name"),
    ("Co", "not-an-email", "long-enough-pw", "valid email"),
    ("Co", "a@b.zm", "short", "10 characters"),
])
def test_create_admin_validation(database, company, email, password, message):
    db = database.SessionLocal()
    with pytest.raises(AdminError, match=message):
        create_admin(db, company, email, password)
    db.close()


def test_create_admin_rejects_duplicate_email(database):
    db = database.SessionLocal()
    create_admin(db, "Co", "a@b.zm", "long-enough-pw")
    with pytest.raises(AdminError, match="already in use"):
        create_admin(db, "Other Co", "A@B.zm", "long-enough-pw")
    db.close()


def test_command_asks_for_password_hidden_and_confirms_it(database, capsys):
    asked_plain: list[str] = []
    answers = iter(["Kafue Solar", "owner@kafue.zm"])
    secrets_typed = iter(["short", "long-enough-pw", "different-pw", "long-enough-pw", "long-enough-pw"])

    def fake_input(prompt):
        asked_plain.append(prompt)
        return next(answers)

    code = main([], input_fn=fake_input, getpass_fn=lambda prompt: next(secrets_typed), database=database)
    out = capsys.readouterr().out
    assert code == 0
    assert asked_plain == ["Company name: ", "Admin email: "]  # the password is never asked in plain text
    assert "Use at least 10 characters." in out and "don't match" in out
    assert "long-enough-pw" not in out
    db = database.SessionLocal()
    user = db.scalar(select(User).where(User.email == "owner@kafue.zm"))
    assert user is not None and user.role == "admin" and verify_password("long-enough-pw", user.password_hash)
    db.close()


def test_command_gives_up_after_three_bad_passwords(database, capsys):
    code = main(["--company", "Co", "--email", "a@b.zm"], getpass_fn=lambda prompt: "short", database=database)
    assert code == 1
    assert "Admin not created" in capsys.readouterr().err


# --- Mock-only demo Admin -----------------------------------------------------------------------

def _printed_password(out: str) -> str:
    line = next(line for line in out.splitlines() if "Password:" in line)
    return line.split("Password:")[1].strip()


def test_mock_mode_creates_demo_admin_and_prints_it(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("TUMI_DEMO_PASSWORD", raising=False)
    app = create_app(make_settings(tmp_path, "mock"))
    with TestClient(app) as client:
        out = capsys.readouterr().out
        assert DEMO_ADMIN_EMAIL in out
        password = _printed_password(out)
        r = client.post("/api/auth/login", json={"email": DEMO_ADMIN_EMAIL, "password": password})
        assert r.status_code == 200
        assert client.get("/api/me").json()["user"]["role"] == "admin"
    # a restart sets a fresh password and prints it again
    with TestClient(create_app(make_settings(tmp_path, "mock"))) as client:
        second = _printed_password(capsys.readouterr().out)
        assert second != password
        assert client.post("/api/auth/login", json={"email": DEMO_ADMIN_EMAIL, "password": second}).status_code == 200


def test_demo_password_can_be_fixed_with_env(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("TUMI_DEMO_PASSWORD", "my-fixed-demo-pw")
    with TestClient(create_app(make_settings(tmp_path, "mock"))):
        assert _printed_password(capsys.readouterr().out) == "my-fixed-demo-pw"


def test_live_mode_never_creates_or_prints_a_demo_admin(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("TUMI_DEMO_PASSWORD", "should-never-appear")
    app = create_app(make_settings(tmp_path, "live"))
    with TestClient(app) as client:
        out = capsys.readouterr().out
        assert DEMO_ADMIN_EMAIL not in out and "Password:" not in out and "should-never-appear" not in out
        db = app.state.tumi.db.SessionLocal()
        assert db.scalars(select(User)).all() == []
        assert db.scalars(select(Company)).all() == []
        db.close()
        r = client.post("/api/auth/login", json={"email": DEMO_ADMIN_EMAIL, "password": "should-never-appear"})
        assert r.status_code == 401


# --- sign-in never reveals whether an email exists -----------------------------------------------------

def test_sign_in_error_is_the_same_for_unknown_email_and_wrong_password(env):  # noqa: F811
    app, client, _ = env
    unknown = client.post("/api/auth/login", json={"email": "nobody@nowhere.zm", "password": "whatever-pass"})
    wrong = client.post("/api/auth/login", json={"email": "admin@a.test", "password": "wrong-password"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_admin_can_reset_a_password(env):  # noqa: F811
    app, _, _ = env
    admin = login(app)
    agent_id = next(u["id"] for u in admin.get("/api/team").json()["items"] if u["email"] == "agent@a.test")
    assert admin.patch(f"/api/team/{agent_id}", json={"password": "a-brand-new-password"}).status_code == 200
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "agent@a.test", "password": PASSWORD}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "agent@a.test", "password": "a-brand-new-password"}).status_code == 200


# --- per-user preferences -------------------------------------------------------------------------------

def test_dismissing_the_data_policy_notice_is_remembered_per_user(env):  # noqa: F811
    app, _, _ = env
    sup = login(app, "supervisor")
    assert sup.get("/api/me").json()["preferences"]["data_policy_notice_dismissed"] is False
    r = sup.put("/api/me/preferences", json={"data_policy_notice_dismissed": True})
    assert r.status_code == 200
    assert login(app, "supervisor").get("/api/me").json()["preferences"]["data_policy_notice_dismissed"] is True
    assert login(app, "agent").get("/api/me").json()["preferences"]["data_policy_notice_dismissed"] is False
    assert sup.put("/api/me/preferences", json={"is_admin": True}).status_code == 422
    assert sup.put("/api/me/preferences", json={"data_policy_notice_dismissed": "yes"}).status_code == 422


# --- recording uploads ------------------------------------------------------------------------------------

def wav_bytes(ms=500) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * (8 * ms))
    return buf.getvalue()


def upload(client, files, consent="CF-2026-014", language="ny"):
    return client.post("/api/training/uploads", data={"consent_form": consent, "language": language}, files=files)


def test_upload_recordings_with_consent_form(env):  # noqa: F811
    app, _, _ = env
    sup = login(app, "supervisor")
    r = upload(sup, [("files", ("field-1.wav", wav_bytes(1500), "audio/wav")),
                     ("files", ("field-2.mp3", b"ID3\x04\x00\x00" + b"\x00" * 64, "audio/mpeg"))])
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert [i["filename"] for i in items] == ["field-1.wav", "field-2.mp3"]
    assert items[0]["duration_ms"] == 1500 and items[1]["duration_ms"] is None
    assert all(i["consent_form"] == "CF-2026-014" and i["source"] == "upload" for i in items)

    listed = sup.get("/api/training/recordings").json()["items"]
    assert {i["id"] for i in listed} == {i["id"] for i in items}
    summary = sup.get("/api/training/summary").json()
    assert summary["recordings"] == 2 and summary["by_consent"]["consent_form"] == 2
    audio = sup.get(items[0]["audio_url"])
    assert audio.status_code == 200 and audio.content.startswith(b"RIFF")
    audit = sup.get("/api/audit", params={"kind": "data"}).json()["items"][0]["summary"]
    assert "uploaded 2 recordings under consent form CF-2026-014" in audit

    # transcribe one, then it can go into a dataset version
    r = sup.patch(f"/api/training/recordings/{items[0]['id']}", json={"transcript": "ndalipira kale", "transcription_status": "human_reviewed"})
    assert r.status_code == 200 and r.json()["transcription_status"] == "human_reviewed"
    admin = login(app)
    ds = admin.post("/api/training/datasets", json={})
    assert ds.status_code == 200 and admin.get("/api/training/datasets").json()["items"][0]["size"] == 1


@pytest.mark.parametrize("files,consent,status,message", [
    ([("files", ("a.wav", wav_bytes(), "audio/wav"))], "  ", 422, "consent form"),
    ([("files", ("notes.txt", b"hello", "text/plain"))], "CF-1", 415, "WAV, MP3, M4A or OGG"),
    ([("files", ("fake.wav", b"this is not audio at all", "audio/wav"))], "CF-1", 415, "doesn't look like"),
])
def test_upload_validation(env, files, consent, status, message):  # noqa: F811
    app, _, _ = env
    r = upload(login(app, "supervisor"), files, consent=consent)
    assert r.status_code == status and message in r.json()["detail"]
    assert login(app).get("/api/training/recordings").json()["items"] == []  # nothing half-saved


def test_upload_permissions_and_isolation(env):  # noqa: F811
    app, _, _ = env
    files = [("files", ("a.wav", wav_bytes(), "audio/wav"))]
    assert upload(login(app, "agent"), files).status_code == 403
    assert upload(login(app, "viewer"), files).status_code == 403
    rec = upload(login(app, "supervisor"), files).json()["items"][0]
    other = login(app, "admin", "b")
    assert other.get("/api/training/recordings").json()["items"] == []
    assert other.get(rec["audio_url"]).status_code == 404
    assert other.patch(f"/api/training/recordings/{rec['id']}", json={"transcript": "x"}).status_code == 404

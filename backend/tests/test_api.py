"""API tests: sign-in, roles, simulator calls, handovers, promises, tickets, rules,
conversation lines, settings, data and training, and live updates."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from tumi.app import create_app
from tumi.config import load_settings
from tumi.db import Recording
from tumi.seed import create_company, create_user

PASSWORD = "correct-horse-battery"
ROLES = ("admin", "supervisor", "agent", "viewer")


@pytest.fixture
def env(tmp_path):
    settings = dataclasses.replace(
        load_settings(), mode="mock", database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}",
        data_dir=tmp_path, frontend_dist=tmp_path / "no-dist", twilio_account_sid=None, twilio_auth_token=None,
        google_credentials=None,
    )
    app = create_app(settings)
    st = app.state.tumi
    db = st.db.SessionLocal()
    companies = {}
    for key, name in (("a", "Lusaka Solar Co."), ("b", "Copperbelt Sun Ltd")):
        c = create_company(db, name)
        for role in ROLES:
            create_user(db, c, f"{role}@{key}.test", f"{key.upper()} {role.title()}", role, PASSWORD)
        companies[key] = c.id
    db.commit()
    db.close()
    with TestClient(app) as client:
        yield app, client, companies


def login(app, role="admin", company="a") -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": f"{role}@{company}.test", "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


def sim_call(client: TestClient, phone="+260966000517") -> str:
    r = client.post("/api/simulator/calls", json={"caller_phone": phone})
    assert r.status_code == 200, r.text
    return r.json()["call"]["id"]


def say(client, call_id, text):
    r = client.post(f"/api/simulator/calls/{call_id}/turns", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


# --- accounts and roles ----------------------------------------------------------------------

def test_sign_in_required(env):
    app, client, _ = env
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/calls").status_code == 401
    bad = client.post("/api/auth/login", json={"email": "admin@a.test", "password": "wrong-password"})
    assert bad.status_code == 401


def test_sign_in_and_out(env):
    app, _, _ = env
    c = login(app, "supervisor")
    me = c.get("/api/me").json()
    assert me["user"]["role"] == "supervisor" and me["mode"] == "mock"
    assert "lines.edit" in me["permissions"] and "rules.edit" not in me["permissions"]
    cookie = c.cookies.get("tumi_session")
    assert cookie and "password" not in str(me)
    c.post("/api/auth/logout")
    assert TestClient(app, cookies={"tumi_session": cookie}).get("/api/me").status_code == 401


def test_login_rate_limited(env):
    app, client, _ = env
    for _ in range(8):
        client.post("/api/auth/login", json={"email": "viewer@a.test", "password": "nope-nope-nope"})
    r = client.post("/api/auth/login", json={"email": "viewer@a.test", "password": PASSWORD})
    assert r.status_code == 429


def test_viewer_is_read_only(env):
    app, _, _ = env
    admin = login(app)
    call_id = sim_call(admin)
    viewer = login(app, "viewer")
    assert viewer.get(f"/api/calls/{call_id}").status_code == 200
    r = viewer.post("/api/simulator/calls", json={"caller_phone": "+260966000517"})
    assert r.status_code == 403 and "Admin" in r.json()["detail"]["roles"]
    assert viewer.put("/api/rules", json={}).status_code in (403, 422)
    assert viewer.post("/api/promises/reconcile").status_code == 403
    assert viewer.post(f"/api/calls/{call_id}/takeover").status_code == 403


# --- simulator → call history and detail ---------------------------------------------------------

def test_simulator_promise_call_is_stored_with_proof(env):
    app, _, _ = env
    c = login(app, "agent")
    call_id = sim_call(c)
    say(c, call_id, "Nambala yanga ndi 100517")
    say(c, call_id, "Ndilibe ndalama, nizalipila")
    say(c, call_id, "K100")
    say(c, call_id, "mawa")
    out = say(c, call_id, "Eya")
    assert [t["line_key"] for t in out["turns"] if t["speaker"] == "agent"] == ["promise_saved", "anything_else"]
    say(c, call_id, "Ayi, zikomo")

    detail = c.get(f"/api/calls/{call_id}").json()
    call = detail["call"]
    assert call["status"] == "ended" and call["outcome"] == "resolved" and call["account_no"] == "100517"
    assert call["caller_ref"].startswith("+260") and "000517" not in call["caller_ref"]
    speakers = [t["speaker"] for t in detail["turns"]]
    assert speakers[0] == "agent" and "caller" in speakers
    caller_turn = next(t for t in detail["turns"] if t["speaker"] == "caller")
    assert caller_turn["typed"] is True and caller_turn["confidence"] is None
    agent_turn = detail["turns"][0]
    assert agent_turn["review_status"] == "draft" and agent_turn["gloss"]
    ops = [(g["op"], g["allowed"]) for g in detail["gateway"]]
    assert ("verify_caller", True) in ops and ("record_promise", True) in ops
    assert all("100517" not in str(g) for g in detail["gateway"])  # redacted
    assert len(detail["promises"]) == 1 and detail["promises"][0]["status"] == "upcoming"

    listing = c.get("/api/calls", params={"q": call_id}).json()
    assert listing["total"] == 1

    today = c.get("/api/today").json()
    assert today["calls_handled"] == 1 and today["promises_recorded"] == 1
    assert today["resolved_without_staff"] == 1 and today["includes_mock"] is True


def test_unlock_code_never_stored(env):
    app, _, _ = env
    c = login(app)
    call_id = sim_call(c, "+260971000234")
    say(c, call_id, "100234")
    out = say(c, call_id, "unlock code please")
    import re
    agent = next(t for t in out["turns"] if t["line_key"] == "unlock_code")
    assert not re.search(r"\d{4}-\d{4}-\d{4}", agent["text"] + (agent["gloss"] or ""))
    detail = c.get(f"/api/calls/{call_id}").json()
    assert not re.search(r"\d{4}-\d{4}-\d{4}", str(detail))


def test_today_empty_state_has_no_numbers(env):
    app, _, _ = env
    t = login(app, "viewer", "b").get("/api/today").json()
    assert t["total_calls_ever"] == 0 and t["calls_handled"] == 0 and t["by_language"] == []
    assert t["includes_mock"] is False


# --- handover queue and take over -----------------------------------------------------------------

def test_handover_queue_and_take_over(env):
    app, _, _ = env
    sup = login(app, "supervisor")
    call_id = sim_call(sup)
    say(sup, call_id, "100517")
    say(sup, call_id, "Ndalipira kale pa Airtel")
    say(sup, call_id, "blah")
    out = say(sup, call_id, "hmm what")
    assert out["call"]["status"] == "waiting_for_staff"
    agent = login(app, "agent")
    queue = agent.get("/api/handovers").json()["items"]
    assert [q["id"] for q in queue] == [call_id]
    item = queue[0]
    assert item["handover_reason"] == "Two misunderstandings in a row."
    assert "a payment they made" in item["handover_summary"] and "•••517" in item["handover_summary"]
    # caller keeps talking while waiting; Tumi stays quiet
    out = say(sup, call_id, "Hello?")
    assert [t["speaker"] for t in out["turns"]] == ["caller"]
    # staff can't reply before taking over
    assert agent.post(f"/api/calls/{call_id}/staff-turns", json={"text": "Hi"}).status_code == 409
    r = agent.post(f"/api/calls/{call_id}/takeover")
    assert r.status_code == 200 and r.json()["call"]["status"] == "with_staff"
    assert agent.post(f"/api/calls/{call_id}/takeover").status_code == 409
    r = agent.post(f"/api/calls/{call_id}/staff-turns", json={"text": "Muli bwanji, ndine Mary wa ku ofesi."})
    assert r.status_code == 200 and r.json()["turn"]["speaker"] == "staff"
    r = agent.post(f"/api/calls/{call_id}/end")
    assert r.json()["call"]["outcome"] == "handled_by_staff"
    assert agent.get("/api/handovers").json()["items"] == []


def test_taking_over_a_live_call_needs_supervisor(env):
    app, _, _ = env
    agent = login(app, "agent")
    call_id = sim_call(agent)
    r = agent.post(f"/api/calls/{call_id}/takeover")
    assert r.status_code == 403 and "Supervisor" in r.json()["detail"]["roles"]
    sup = login(app, "supervisor")
    assert sup.post(f"/api/calls/{call_id}/takeover").status_code == 200
    # Tumi no longer answers the caller
    out = say(agent, call_id, "100517")
    assert [t["speaker"] for t in out["turns"]] == ["caller"]


def test_caller_asking_for_person_hands_over(env):
    app, _, _ = env
    c = login(app)
    call_id = sim_call(c)
    out = say(c, call_id, "Ndifuna kulankhula ndi munthu")
    assert out["call"]["status"] == "waiting_for_staff"
    assert out["call"]["handover_reason"] == "Caller asked for a person."
    c.post(f"/api/simulator/calls/{call_id}/hangup")
    assert c.get(f"/api/calls/{call_id}").json()["call"]["outcome"] == "handed_over"


# --- tickets ---------------------------------------------------------------------------------------

def test_payment_check_and_fault_tickets(env):
    app, _, _ = env
    c = login(app, "agent")
    call_id = sim_call(c)
    say(c, call_id, "100517, ndalipira kale pa Airtel koma magetsi yazima")
    say(c, call_id, "fault")
    say(c, call_id, "The battery does not charge at night")
    say(c, call_id, "yes")
    tickets = c.get("/api/tickets").json()
    kinds = sorted(t["kind"] for t in tickets["items"])
    assert kinds == ["fault", "payment_check"]
    check = next(t for t in tickets["items"] if t["kind"] == "payment_check")
    assert "Airtel Money" in check["summary"] and check["status"] == "open"
    me = c.get("/api/me").json()["user"]["id"]
    r = c.patch(f"/api/tickets/{check['id']}", json={"owner_id": me, "status": "resolved"})
    assert r.status_code == 200 and r.json()["status"] == "resolved" and r.json()["resolved_by"] == "A Agent"
    audit = c.get("/api/audit", params={"kind": "ticket"}).json()["items"]
    assert "status from open to resolved" in audit[0]["summary"]
    assert login(app, "viewer").patch(f"/api/tickets/{check['id']}", json={"status": "open"}).status_code == 403
    assert c.patch(f"/api/tickets/{check['id']}", json={"status": "done"}).status_code == 422


# --- promises: kept or missed only from payment data ----------------------------------------------

def test_promise_kept_only_from_payment_records(env):
    app, _, _ = env
    sup = login(app, "supervisor")
    call_id = sim_call(sup, "+260977000842")
    say(sup, call_id, "100842")
    say(sup, call_id, "I will pay 60 tomorrow")
    say(sup, call_id, "yes")
    assert sup.post("/api/promises/reconcile").json() == {"kept": 0, "missed": 0, "unchanged": 1}
    p = sup.get("/api/promises").json()["items"][0]
    assert p["status"] == "upcoming"
    r = sup.post("/api/simulator/payments", json={"account_no": "100842", "amount": 60})
    assert r.status_code == 200 and r.json()["reconciled"]["kept"] == 1
    p = sup.get("/api/promises").json()["items"][0]
    assert p["status"] == "kept" and p["status_evidence"]["paid_total"] == 60
    assert p["status_evidence"]["payments"][0]["ref"].startswith("MOCK-")


def test_promise_missed_when_records_cover_due_date(env):
    app, _, _ = env
    sup = login(app, "supervisor")
    call_id = sim_call(sup)
    say(sup, call_id, "100517")
    say(sup, call_id, "promise")
    say(sup, call_id, "100")
    say(sup, call_id, "lero")
    say(sup, call_id, "eya")
    counts = sup.post("/api/promises/reconcile").json()
    assert counts["missed"] == 1
    p = sup.get("/api/promises", params={"status": "missed"}).json()
    assert p["counts"]["missed"] == 1 and p["items"][0]["status_evidence"]["paid_total"] == 0


# --- rules + audit trail ------------------------------------------------------------------------------

RULES = dict(promise_window_days=7, min_part_payment=50, max_promises_per_call=1, max_unlocks_per_call=1,
             max_payment_checks_per_call=1, low_confidence_threshold=0.6)


def test_rule_changes_are_audited(env):
    app, _, _ = env
    admin = login(app)
    r = admin.put("/api/rules", json={**RULES, "promise_window_days": 10, "min_part_payment": 75})
    assert r.status_code == 200 and sorted(r.json()["changed"]) == ["min_part_payment", "promise_window_days"]
    history = admin.get("/api/rules").json()["history"]
    summaries = [h["summary"] for h in history]
    assert "A Admin changed promise window from 7 days to 10 days." in summaries
    assert "A Admin changed minimum part-payment from K50 to K75." in summaries
    assert all(h["actor_name"] == "A Admin" for h in history)
    assert login(app, "supervisor").put("/api/rules", json=RULES).status_code == 403
    bad = admin.put("/api/rules", json={**RULES, "promise_window_days": 0})
    assert bad.status_code == 422


def test_new_rules_apply_to_new_calls(env):
    app, _, _ = env
    admin = login(app)
    admin.put("/api/rules", json={**RULES, "min_part_payment": 150})
    call_id = sim_call(admin)
    say(admin, call_id, "100517")
    say(admin, call_id, "promise")
    out = say(admin, call_id, "100")
    agent = [t for t in out["turns"] if t["speaker"] == "agent"][0]
    assert agent["line_key"] == "promise_amount_too_low" and "K150" in agent["text"]


# --- conversation lines ------------------------------------------------------------------------------

def test_line_review_workflow(env):
    app, _, _ = env
    sup = login(app, "supervisor")
    lines = sup.get("/api/conversation/lines").json()
    greeting = next(i for i in lines["items"] if i["key"] == "greeting")
    assert greeting["langs"]["ny"]["status"] == "draft" and greeting["langs"]["bem"]["status"] is None
    assert lines["counts"]["ny"]["draft"] == len(lines["items"])

    bad = sup.put("/api/conversation/lines/promise_saved/ny", json={"text": "Zikomo, K{amount}."})
    assert bad.status_code == 422 and "{date}" in bad.json()["detail"]
    wav = ("line.wav", b"RIFF....WAVEfmt ", "audio/wav")
    assert sup.post("/api/conversation/lines/anything_else/ny/recording", files={"file": wav}).status_code == 409
    assert sup.post("/api/conversation/lines/anything_else/ny/status", json={"status": "reviewed"}).status_code == 200
    assert sup.post("/api/conversation/lines/anything_else/ny/recording",
                    files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 415
    assert sup.post("/api/conversation/lines/anything_else/ny/recording", files={"file": wav}).status_code == 200
    state = next(i for i in sup.get("/api/conversation/lines").json()["items"] if i["key"] == "anything_else")["langs"]["ny"]
    assert state["status"] == "recorded" and state["has_recording"] and state["reviewed_by"] == "A Supervisor"
    assert sup.get("/api/conversation/lines/anything_else/ny/recording").content.startswith(b"RIFF")
    # editing the text puts it back to draft and drops the recording
    assert sup.put("/api/conversation/lines/anything_else/ny", json={"text": "Pali chinanso?"}).status_code == 200
    state = next(i for i in sup.get("/api/conversation/lines").json()["items"] if i["key"] == "anything_else")["langs"]["ny"]
    assert state["status"] == "draft" and not state["has_recording"] and state["edited"]
    # agents can't edit lines
    assert login(app, "agent").put("/api/conversation/lines/anything_else/ny", json={"text": "x"}).status_code == 403
    # a Bemba line must be written before review
    assert sup.post("/api/conversation/lines/goodbye/bem/status", json={"status": "reviewed"}).status_code == 409
    flow = sup.get("/api/conversation/flow").json()
    assert {n["id"] for n in flow["nodes"]} >= {"greeting", "verify", "menu", "handover"}


def test_edited_line_is_spoken_on_next_call(env):
    app, _, _ = env
    sup = login(app, "supervisor")
    sup.put("/api/conversation/lines/verified/ny", json={"text": "Zikomo a {first_name}, tikuthandizeni bwanji?"})
    call_id = sim_call(sup)
    out = say(sup, call_id, "100517")
    agent = [t for t in out["turns"] if t["speaker"] == "agent"][0]
    assert agent["text"] == "Zikomo a Chanda, tikuthandizeni bwanji?" and agent["review_status"] == "draft"


# --- settings, integrations, team, secrets ---------------------------------------------------------------

def test_integrations_report_not_connected_with_steps(env):
    app, _, _ = env
    r = login(app, "viewer").get("/api/integrations").json()
    by_id = {i["id"]: i for i in r["items"]}
    assert r["mode"] == "mock"
    assert by_id["twilio"]["status"] == "not_connected" and by_id["twilio"]["steps"]
    assert by_id["google"]["status"] == "not_connected"
    assert by_id["crm"]["status"] == "mock"
    assert login(app, "viewer").get("/api/integrations", params={"refresh": True}).status_code == 403


def test_secrets_never_reach_the_browser(tmp_path, monkeypatch):
    from tumi.telephony.twilio import TwilioClient

    def fake_check(self):
        raise RuntimeError("network disabled in tests")

    monkeypatch.setattr(TwilioClient, "check", fake_check)
    settings = dataclasses.replace(
        load_settings(), mode="mock", database_url=f"sqlite:///{(tmp_path / 's.db').as_posix()}", data_dir=tmp_path,
        frontend_dist=tmp_path / "none", twilio_account_sid="AC_SECRET_SID_123", twilio_auth_token="TOKEN_SECRET_456",
        google_credentials=str(tmp_path / "missing.json"),
    )
    app = create_app(settings)
    db = app.state.tumi.db.SessionLocal()
    c = create_company(db, "Secret Co")
    create_user(db, c, "admin@s.test", "S Admin", "admin", PASSWORD)
    db.commit()
    db.close()
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"email": "admin@s.test", "password": PASSWORD})
        bodies = [client.get(p).text for p in ("/api/me", "/api/settings", "/api/integrations?refresh=true",
                                                 "/api/audit", "/api/today")]
    joined = " ".join(bodies)
    assert "AC_SECRET_SID_123" not in joined and "TOKEN_SECRET_456" not in joined
    assert "Couldn't reach Twilio" in joined  # a real failed check, not a fake success


def test_retention_and_team_management(env):
    app, _, _ = env
    admin = login(app)
    r = admin.put("/api/settings", json={"retention_days": 60})
    assert r.status_code == 200
    s = admin.get("/api/settings").json()
    assert s["company"]["retention_days"] == 60 and any("never sold" in line for line in s["data_policy"])
    audit = admin.get("/api/audit", params={"kind": "settings"}).json()["items"]
    assert "from 90 to 60 days" in audit[0]["summary"]
    assert login(app, "supervisor").put("/api/settings", json={"retention_days": 30}).status_code == 403
    assert admin.put("/api/settings", json={"retention_days": 1}).status_code == 422

    r = admin.post("/api/team", json={"email": "new@a.test", "name": "New Person", "role": "agent", "password": "short"})
    assert r.status_code == 422
    r = admin.post("/api/team", json={"email": "new@a.test", "name": "New Person", "role": "agent",
                                      "password": "a-long-enough-password"})
    assert r.status_code == 200
    me = admin.get("/api/me").json()["user"]["id"]
    assert admin.patch(f"/api/team/{me}", json={"role": "viewer"}).status_code == 409  # last admin
    numbers = admin.post("/api/settings/numbers", json={"e164": "0977", "label": "Main"})
    assert numbers.status_code == 422
    assert admin.post("/api/settings/numbers", json={"e164": "+260211123456", "label": "Main"}).status_code == 200


def test_recordings_deleted_after_retention(env):
    app, client, companies = env
    st = app.state.tumi
    admin = login(app)
    call_id = sim_call(admin)
    admin.post(f"/api/simulator/calls/{call_id}/hangup")
    f = st.settings.data_dir / "old.wav"
    f.write_bytes(b"RIFF")
    db = st.db.SessionLocal()
    old = datetime.now(timezone.utc) - timedelta(days=100)
    db.add(Recording(id="REC-OLD1", company_id=companies["a"], call_id=call_id, path=str(f), duration_ms=1000,
                     language="ny", created_at=old, delete_after=old + timedelta(days=90)))
    db.commit()
    from tumi.calls import purge_expired_recordings
    assert purge_expired_recordings(db) == 1
    db.close()
    assert not f.exists()
    assert "deleted at the end of the retention period" in str(admin.get("/api/audit", params={"kind": "data"}).json())


# --- data and training ----------------------------------------------------------------------------------

def test_training_empty_states_and_wer(env):
    app, _, companies = env
    admin = login(app)
    summary = admin.get("/api/training/summary").json()
    assert summary["recordings"] == 0 and summary["datasets"] == 0 and summary["benchmarks"] == 0
    assert admin.get("/api/training/benchmarks").json()["items"] == []
    assert admin.post("/api/training/datasets", json={}).status_code == 409

    st = app.state.tumi
    call_id = sim_call(admin)
    db = st.db.SessionLocal()
    now = datetime.now(timezone.utc)
    db.add(Recording(id="REC-0001", company_id=companies["a"], call_id=call_id, path="x.wav", duration_ms=60000,
                     language="ny", created_at=now, delete_after=now + timedelta(days=90)))
    db.commit()
    db.close()
    assert admin.patch("/api/training/recordings/REC-0001", json={"transcription_status": "human_reviewed"}).status_code == 422
    r = admin.patch("/api/training/recordings/REC-0001", json={"transcript": "ndalipira kale", "transcription_status": "human_reviewed",
                                                               "speaker_group": "female 18-35"})
    assert r.status_code == 200
    ds = admin.post("/api/training/datasets", json={"notes": "first"}).json()
    assert ds["name"] == "v1"
    r = admin.post("/api/training/benchmarks", json={"dataset_version_id": ds["id"], "model": "mock-stt", "rows": [
        {"language": "ny", "speaker_group": "female 18-35", "reference": "ndalipira kale pa airtel", "hypothesis": "ndalipira pa airtel"},
        {"language": "ny", "speaker_group": "female 18-35", "reference": "zikomo", "hypothesis": "zikomo"},
    ]})
    group = r.json()["groups"][0]
    assert group["wer"] == pytest.approx(1 / 5) and group["utterances"] == 2
    assert login(app, "supervisor").post("/api/training/datasets", json={}).status_code == 403


# --- live updates -------------------------------------------------------------------------------------

def test_websocket_pushes_live_turns(env):
    app, client, _ = env
    viewer = login(app, "viewer")
    token = viewer.cookies.get("tumi_session")
    with client.websocket_connect("/api/ws", headers={"cookie": f"tumi_session={token}"}) as ws:
        assert ws.receive_json()["type"] == "hello"
        admin = login(app)
        call_id = sim_call(admin)
        seen = []
        while len(seen) < 3:
            seen.append(ws.receive_json())
        assert seen[0]["type"] == "call.started" and seen[0]["call"]["id"] == call_id
        assert any(e["type"] == "call.turn" and e["turn"]["line_key"] == "greeting" for e in seen)


def test_websocket_requires_sign_in(env):
    app, client, _ = env
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/ws") as ws:
            ws.receive_json()

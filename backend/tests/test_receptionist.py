"""Receptionist mode: Retell signatures, triage rules, visit slots, and the
whole call path from Retell's webhook to the staff web app."""

from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from tumi.app import create_app
from tumi.config import load_settings
from tumi.db import PhoneNumber, RetellCall
from tumi.receptionist import desk, retell
from tumi.receptionist.tools import TOOLS, tool_specs
from tumi.seed import create_company, create_user

KEY = "key_test_123"
PASSWORD = "correct-horse-battery"
LINE = "+13125550100"
KNOWN_CALLER = "+13125550142"   # Dana Whitfield in the mock service desk
NEW_CALLER = "+13125550999"
TZ = ZoneInfo("America/Chicago")
MONDAY_7AM = datetime(2027, 1, 4, 7, 0, tzinfo=TZ)


# --- signatures ------------------------------------------------------------------------

def test_signature_accepts_only_the_exact_body_within_five_minutes():
    body = '{"event":"call_started"}'
    sig = retell.sign(body, KEY, timestamp_ms=1_000_000)
    assert retell.verify(body, KEY, sig, now_ms=1_000_000 + 60_000)
    assert not retell.verify(body + " ", KEY, sig, now_ms=1_000_000)
    assert not retell.verify(body, "other-key", sig, now_ms=1_000_000)
    assert not retell.verify(body, KEY, sig, now_ms=1_000_000 + 6 * 60_000)
    assert not retell.verify(body, KEY, None)
    assert not retell.verify(body, KEY, "v=abc,d=123")
    assert not retell.verify(body, "", sig, now_ms=1_000_000)


def test_signature_matches_retells_published_format():
    # v=<ms>,d=<64 hex chars>, HMAC-SHA256 over body + timestamp
    sig = retell.sign("{}", "k", timestamp_ms=1714608475945)
    assert sig == "v=1714608475945,d=" + sig.split("d=")[1] and len(sig.split("d=")[1]) == 64


# --- triage ----------------------------------------------------------------------------

@pytest.mark.parametrize("problem,level,trade", [
    ("I can smell gas in the kitchen", "emergency", None),
    ("my carbon monoxide alarm keeps going off", "emergency", None),
    ("A pipe burst and there's water everywhere", "emergency", "plumbing"),
    ("the basement is flooding", "emergency", None),
    ("sparks are coming out of the furnace", "emergency", "hvac"),
    ("We have no heat and there's a newborn in the house", "emergency", "hvac"),
    ("the furnace stopped and we have no heat", "urgent", "hvac"),
    ("my AC is not working", "urgent", "hvac"),
    ("there's no hot water", "urgent", "plumbing"),
    ("the toilet is clogged and won't flush", "urgent", "plumbing"),
    ("there is a leak under the sink", "urgent", "plumbing"),
    ("I'd like my furnace serviced before winter", "routine", "hvac"),
    ("can I get a quote for a new tap", "routine", "plumbing"),
    ("hello", "routine", None),
])
def test_triage_rules(problem, level, trade):
    t = desk.triage(problem)
    assert (t.level, t.trade) == (level, trade)
    assert (t.safety is not None) <= t.is_emergency  # safety guidance only ever with emergencies


def test_gas_emergency_tells_caller_to_leave():
    assert "leave the building" in desk.triage("strong gas smell").safety.lower()


# --- slots -----------------------------------------------------------------------------

def test_slots_respect_notice_working_days_and_bookings():
    d = desk.MockServiceDesk()
    slots = d.available_slots("plumbing", MONDAY_7AM, limit=5)
    # 7am Monday: the 8-10 window is under two hours away, so the first offer is 10-12.
    assert [s.slot_id for s in slots[:3]] == ["plumbing-2027-01-04-10", "plumbing-2027-01-04-13", "plumbing-2027-01-04-15"]
    d.book(slots[0], MONDAY_7AM, call_id="CALL-1", name="A B", address="1 Main St", problem="drip", phone=NEW_CALLER)
    assert slots[0].slot_id not in [s.slot_id for s in d.available_slots("plumbing", MONDAY_7AM, limit=5)]
    with pytest.raises(desk.DeskError):
        d.book(slots[0], MONDAY_7AM, call_id="CALL-2", name="C D", address="2 Main St", problem="drip", phone=None)
    # hvac has its own technician, so the same window is still open there
    assert d.available_slots("hvac", MONDAY_7AM)[0].slot_id == "hvac-2027-01-04-10"
    saturday_evening = datetime(2027, 1, 9, 18, 0, tzinfo=TZ)
    assert d.available_slots("plumbing", saturday_evening)[0].day == date(2027, 1, 11)  # Sunday skipped
    assert desk.parse_slot_id("plumbing-2027-01-10-08") is None      # a Sunday
    assert desk.parse_slot_id("plumbing-2027-01-04-09") is None      # not a real window
    assert desk.parse_slot_id("roofing-2027-01-04-08") is None
    assert desk.MockServiceDesk(state=d.export_state()).bookings() == d.bookings()


def test_tool_list_matches_what_the_server_runs():
    specs = tool_specs("https://tumi.example.com/")
    assert [s["url"] for s in specs][0] == "https://tumi.example.com/retell/functions/lookup_caller"
    for tool in TOOLS:
        assert tool["parameters"]["type"] == "object" and tool["description"]


# --- the call path -----------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch):
    settings = dataclasses.replace(
        load_settings(), mode="mock", database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}",
        data_dir=tmp_path, frontend_dist=tmp_path / "no-dist", twilio_account_sid=None, twilio_auth_token=None,
        google_credentials=None, retell_api_key=KEY, retell_default_company=None,
    )
    app = create_app(settings)
    db = app.state.tumi.db.SessionLocal()
    a = create_company(db, "Northside Plumbing & Heating")
    b = create_company(db, "Other Plumbing Ltd")
    create_user(db, a, "admin@a.test", "A Admin", "admin", PASSWORD)
    create_user(db, b, "admin@b.test", "B Admin", "admin", PASSWORD)
    db.add(PhoneNumber(company_id=a.id, e164=LINE, label="Main line"))
    db.commit()
    db.close()
    # A fixed clock so offered visit times are the same on every run.
    monkeypatch.setattr("tumi.receptionist.service.desk_now", lambda _settings: MONDAY_7AM)
    with TestClient(app) as client:
        yield app, client


def post(client, path, body, key=KEY):
    raw = json.dumps(body)
    return client.post(path, content=raw, headers={"x-retell-signature": retell.sign(raw, key),
                                                   "content-type": "application/json"})


def retell_call(call_id="rc_1", caller=KNOWN_CALLER, **extra):
    return {"call_id": call_id, "call_type": "phone_call", "from_number": caller, "to_number": LINE,
            "direction": "inbound", "start_timestamp": 1798000000000, **extra}


def fn(client, name, args, call):
    r = post(client, f"/retell/functions/{name}", {"name": name, "args": args, "call": call})
    assert r.status_code == 200, r.text
    return r.json()


def staff(app, who="a") -> TestClient:
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": f"admin@{who}.test", "password": PASSWORD}).status_code == 200
    return c


def test_requests_without_a_valid_signature_are_refused(env):
    app, client = env
    body = {"event": "call_started", "call": retell_call()}
    assert post(client, "/retell/webhook", body, key="wrong").status_code == 401
    assert client.post("/retell/webhook", json=body).status_code == 401
    assert post(client, "/retell/functions/lookup_caller", {"name": "lookup_caller", "args": {}, "call": retell_call()},
                key="wrong").status_code == 401
    assert staff(app).get("/api/calls").json()["total"] == 0


def test_not_connected_without_an_api_key(tmp_path):
    settings = dataclasses.replace(load_settings(), mode="mock", database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}",
                                   data_dir=tmp_path, frontend_dist=tmp_path / "no-dist", retell_api_key=None)
    with TestClient(create_app(settings)) as client:
        assert client.post("/retell/webhook", json={"event": "call_started", "call": retell_call()}).status_code == 503
        assert client.post("/retell/functions/lookup_caller", json={}).status_code == 503


def test_booking_call_end_to_end(env):
    app, client = env
    call = retell_call()
    assert post(client, "/retell/webhook", {"event": "call_started", "call": call}).status_code == 204

    who = fn(client, "lookup_caller", {}, call)
    assert who["known_customer"] and who["first_name"] == "Dana" and who["street_on_file"] == "Maple Street"
    assert "2218" not in json.dumps(who)  # the house number is for the caller to confirm, not for Tumi to read out

    t = fn(client, "triage_problem", {"problem": "the furnace stopped and we have no heat"}, call)
    assert t["urgency"] == "urgent" and t["service_type"] == "hvac" and "safety_instructions" not in t

    slots = fn(client, "check_availability", {"service_type": "hvac"}, call)["slots"]
    assert slots[0] == {"slot_id": "hvac-2027-01-04-10", "when": "Monday 4 January, between 10 am and 12 pm"}

    assert not fn(client, "book_visit", {"slot_id": slots[0]["slot_id"], "name": "Dana Whitfield"}, call)["ok"]
    booked = fn(client, "book_visit", {"slot_id": slots[0]["slot_id"], "name": "Dana Whitfield",
                                       "address": "2218 Maple Street", "problem": "furnace stopped, no heat"}, call)
    assert booked["ok"] and booked["booking_ref"].startswith("VIS-")
    again = fn(client, "book_visit", {"slot_id": slots[0]["slot_id"], "name": "Dana Whitfield",
                                      "address": "2218 Maple Street", "problem": "furnace stopped, no heat"}, call)
    assert again["booking_ref"] == booked["booking_ref"]  # a retry does not double-book

    transcript = [{"role": "agent", "content": "Northside Plumbing and Heating, this is Tumi."},
                  {"role": "user", "content": "Hi, my furnace stopped. Call me on +1 312 555 0142."}]
    post(client, "/retell/webhook", {"event": "transcript_updated", "call": {**call, "transcript_object": transcript}})
    transcript[1]["content"] = "Hi, my furnace stopped and we have no heat."
    transcript.append({"role": "agent", "content": "You're booked for Monday between 10 and 12."})
    post(client, "/retell/webhook", {"event": "call_ended", "call": {
        **call, "transcript_object": transcript, "end_timestamp": 1798000120000, "disconnection_reason": "user_hangup"}})
    post(client, "/retell/webhook", {"event": "call_analyzed", "call": {
        **call, "call_analysis": {"call_summary": "Caller booked a heating visit for Monday morning."}}})

    c = staff(app)
    listed = c.get("/api/calls").json()
    assert listed["total"] == 1
    row = listed["items"][0]
    assert (row["status"], row["outcome"], row["channel"], row["language"]) == ("ended", "resolved", "phone", "en")
    assert row["end_reason"] == "Caller hung up" and row["caller_ref"] != KNOWN_CALLER and "•" in row["caller_ref"]

    detail = c.get(f"/api/calls/{row['id']}")
    assert detail.status_code == 200
    text = detail.text
    data = detail.json()
    turns = data["turns"]
    assert [t["speaker"] for t in turns] == ["agent", "caller", "agent"]
    assert turns[1]["text"] == "Hi, my furnace stopped and we have no heat."  # the revised line replaced the first draft
    assert KNOWN_CALLER not in text and "3125550142" not in text.replace(" ", "")
    ops = [(e["op"], e["allowed"]) for e in data["gateway"]]
    assert ops == [("lookup_caller", True), ("triage_problem", True), ("check_availability", True), ("book_visit", True)]
    assert any(e["op"] == "call_summary" for e in data["events"])
    assert len(data["tickets"]) == 1 and booked["booking_ref"] == data["tickets"][0]["crm_ref"]
    assert "Monday 4 January, between 10 am and 12 pm" in data["tickets"][0]["summary"]

    db = app.state.tumi.db.SessionLocal()
    assert db.get(RetellCall, "rc_1").from_number is None  # the raw number is dropped when the call ends
    db.close()

    # another company sees none of it
    other = staff(app, "b")
    assert other.get("/api/calls").json()["total"] == 0
    assert other.get(f"/api/calls/{row['id']}").status_code == 404
    assert other.get("/api/tickets").json()["items"] == []

    # late requests for an ended call change nothing
    assert not fn(client, "request_handover", {"reason": "late"}, call)["ok"]


def test_emergency_goes_to_the_handover_queue_and_is_never_booked(env):
    app, client = env
    call = retell_call("rc_gas", NEW_CALLER)
    assert fn(client, "lookup_caller", {}, call)["known_customer"] is False  # works even before call_started arrives
    t = fn(client, "triage_problem", {"problem": "I can smell gas near the boiler"}, call)
    assert t["urgency"] == "emergency" and "leave the building" in t["safety_instructions"].lower()
    refused = fn(client, "book_visit", {"slot_id": "hvac-2027-01-04-10", "name": "Sam Lee", "address": "9 Elm Road",
                                        "problem": "gas smell near the boiler"}, call)
    assert not refused["ok"] and "emergency" in refused["error"]

    c = staff(app)
    queue = c.get("/api/handovers").json()
    waiting = queue["items"] if isinstance(queue, dict) else queue
    assert len(waiting) == 1 and waiting[0]["status"] == "waiting_for_staff"
    assert waiting[0]["handover_reason"].startswith("Emergency: Possible gas leak")
    assert c.get("/api/tickets").json()["items"] == []
    took = c.post(f"/api/calls/{waiting[0]['id']}/takeover")  # no Twilio needed: Retell carries the call
    assert took.status_code == 200 and took.json()["call"]["status"] == "with_staff"
    post(client, "/retell/webhook", {"event": "call_ended", "call": {**call, "disconnection_reason": "call_transfer"}})
    assert c.get("/api/calls").json()["items"][0]["outcome"] == "handled_by_staff"


def test_live_receptionist_call_cannot_be_pulled_from_the_agent_yet(env):
    app, client = env
    call = retell_call("rc_live")
    post(client, "/retell/webhook", {"event": "call_started", "call": call})
    c = staff(app)
    live = c.get("/api/calls", params={"status": "live"}).json()["items"][0]
    r = c.post(f"/api/calls/{live['id']}/takeover")
    assert r.status_code == 409 and "still with Tumi" in r.json()["detail"]


def test_taken_slot_is_refused_with_other_times(env):
    app, client = env
    first, second = retell_call("rc_a", KNOWN_CALLER), retell_call("rc_b", NEW_CALLER)
    args = {"slot_id": "plumbing-2027-01-04-10", "name": "Dana Whitfield", "address": "2218 Maple Street",
            "problem": "kitchen tap drips"}
    assert fn(client, "book_visit", args, first)["ok"]
    clash = fn(client, "book_visit", {**args, "name": "Sam Lee", "address": "9 Elm Road"}, second)
    assert not clash["ok"] and clash["slots"][0]["slot_id"] == "plumbing-2027-01-04-13"
    assert staff(app).get("/api/tickets").json()["items"][0]["kind"] == "fault"


def test_callback_request_and_handover(env):
    app, client = env
    call = retell_call("rc_cb", NEW_CALLER)
    logged = fn(client, "log_service_request", {"problem": "quote for a new water softener", "name": "Sam Lee",
                                                "callback_number": "+13125550999"}, call)
    assert logged["ok"] and logged["urgency"] == "routine" and logged["request_ref"].startswith("REQ-")
    assert fn(client, "request_handover", {"reason": "Caller wants to discuss an invoice."}, call)["queued"]
    post(client, "/retell/webhook", {"event": "call_ended", "call": {**call, "disconnection_reason": "agent_hangup"}})
    c = staff(app)
    assert c.get("/api/calls").json()["items"][0]["outcome"] == "handed_over"
    assert "Routine callback requested" in c.get("/api/tickets").json()["items"][0]["summary"]


def test_bad_arguments_and_unknown_lines(env):
    app, client = env
    call = retell_call("rc_x", NEW_CALLER)
    assert not fn(client, "check_availability", {"service_type": "roofing"}, call)["ok"]
    assert not fn(client, "check_availability", {"service_type": "hvac", "earliest_date": "next week"}, call)["ok"]
    assert not fn(client, "triage_problem", {}, call)["ok"]
    assert not fn(client, "no_such_function", {}, call)["ok"]
    assert not fn(client, "book_visit", {"slot_id": "x", "name": "A", "address": "B", "problem": "C"}, call)["ok"]
    stranger = {**retell_call("rc_y", NEW_CALLER), "to_number": "+13125550001"}
    assert "not set up" in fn(client, "lookup_caller", {}, stranger)["error"]
    assert post(client, "/retell/webhook", {"event": "call_started", "call": stranger}).status_code == 204
    assert staff(app).get("/api/calls").json()["total"] == 1  # only rc_x; the unknown line stored nothing
    r = post(client, "/retell/functions/lookup_caller", {"problem": "args only payload"})
    assert r.json()["ok"] is False and "args only" in r.json()["error"]


def test_default_company_takes_browser_test_calls(tmp_path, monkeypatch):
    settings = dataclasses.replace(
        load_settings(), mode="mock", database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}", data_dir=tmp_path,
        frontend_dist=tmp_path / "no-dist", retell_api_key=KEY, retell_default_company="Northside Plumbing & Heating (Demo)")
    app = create_app(settings)
    with TestClient(app) as client:  # start-up creates the receptionist demo company in Mock mode
        web_call = {"call_id": "rc_web", "call_type": "web_call"}
        assert fn(client, "lookup_caller", {}, web_call)["known_customer"] is False
        items = client.get("/api/integrations")
        assert items.status_code == 401  # staff API still needs a sign-in


def test_integrations_show_retell_status(env):
    app, _ = env
    by_id = {i["id"]: i for i in staff(app).get("/api/integrations").json()["items"]}
    assert by_id["retell"]["status"] == "connected" and KEY not in json.dumps(by_id)

"""One solar company can never see or change another company's records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from tumi.db import BenchmarkResult, DatasetVersion, Recording

from .test_api import PASSWORD, env, login, say, sim_call  # noqa: F401  (env is a fixture)


@pytest.fixture
def two_companies(env):  # noqa: F811
    app, client, companies = env
    a = login(app, "admin", "a")
    call_id = sim_call(a)
    say(a, call_id, "100517, ndalipira kale pa Airtel")
    say(a, call_id, "promise")
    say(a, call_id, "100")
    say(a, call_id, "mawa")
    say(a, call_id, "yes")
    say(a, call_id, "blah")
    say(a, call_id, "hmm")  # handed over: shows in A's queue
    a.put("/api/conversation/lines/goodbye/ny", json={"text": "Zikomo poyimba ku {company}."})
    st = app.state.tumi
    db = st.db.SessionLocal()
    now = datetime.now(timezone.utc)
    db.add(Recording(id="REC-AAAA", company_id=companies["a"], call_id=call_id, path=str(st.settings.data_dir / "a.wav"),
                     duration_ms=1000, language="ny", created_at=now, delete_after=now + timedelta(days=90)))
    ds = DatasetVersion(company_id=companies["a"], name="v1", recording_ids=["REC-AAAA"], counts={"ny": 1}, created_by="A")
    db.add(ds)
    db.flush()
    db.add(BenchmarkResult(company_id=companies["a"], dataset_version_id=ds.id, model="m", language="ny",
                           speaker_group="all", wer=0.2, utterances=1, created_by="A"))
    db.commit()
    db.close()
    (st.settings.data_dir / "a.wav").write_bytes(b"RIFF")
    a_data = {
        "call_id": call_id,
        "ticket_id": a.get("/api/tickets").json()["items"][0]["id"],
        "promise_id": a.get("/api/promises").json()["items"][0]["id"],
        "dataset_id": ds.id,
        "admin_id": a.get("/api/me").json()["user"]["id"],
    }
    return app, a, login(app, "admin", "b"), a_data


def test_lists_are_scoped(two_companies):
    app, a, b, data = two_companies
    for path in ("/api/calls", "/api/promises", "/api/tickets", "/api/handovers", "/api/training/recordings",
                 "/api/training/datasets", "/api/training/benchmarks"):
        assert len(a.get(path).json()["items"]) >= 1, path
        assert b.get(path).json()["items"] == [], path
    assert b.get("/api/audit").json()["items"] == []
    assert all(u["email"].endswith("@b.test") for u in b.get("/api/team").json()["items"])
    assert b.get("/api/today").json()["total_calls_ever"] == 0
    assert b.get("/api/rules").json()["history"] == []
    ny_b = next(i for i in b.get("/api/conversation/lines").json()["items"] if i["key"] == "goodbye")["langs"]["ny"]
    assert ny_b["edited"] is False
    assert b.get("/api/search", params={"q": data["call_id"]}).json() == {"calls": [], "promises": [], "tickets": []}
    assert b.get("/api/search", params={"q": "100517"}).json()["calls"] == []


def test_direct_access_to_another_companys_records_is_not_found(two_companies):
    app, a, b, data = two_companies
    cid = data["call_id"]
    assert a.get(f"/api/calls/{cid}").status_code == 200
    for method, path, kwargs in [
        ("get", f"/api/calls/{cid}", {}),
        ("get", f"/api/calls/{cid}/audio", {}),
        ("post", f"/api/calls/{cid}/takeover", {}),
        ("post", f"/api/calls/{cid}/staff-turns", {"json": {"text": "hi"}}),
        ("post", f"/api/calls/{cid}/end", {}),
        ("post", f"/api/simulator/calls/{cid}/turns", {"json": {"text": "hi"}}),
        ("post", f"/api/simulator/calls/{cid}/hangup", {}),
        ("patch", f"/api/tickets/{data['ticket_id']}", {"json": {"status": "resolved"}}),
        ("patch", "/api/training/recordings/REC-AAAA", {"json": {"transcript": "x"}}),
        ("patch", f"/api/team/{data['admin_id']}", {"json": {"active": False}}),
        ("post", "/api/training/benchmarks", {"json": {"dataset_version_id": data["dataset_id"], "model": "m",
                                                       "rows": [{"language": "ny", "reference": "a", "hypothesis": "a"}]}}),
    ]:
        r = getattr(b, method)(path, **kwargs)
        assert r.status_code == 404, (method, path, r.status_code, r.text)
    # nothing changed for company A
    detail = a.get(f"/api/calls/{cid}").json()
    assert detail["call"]["status"] == "waiting_for_staff"
    assert all(t["speaker"] != "staff" for t in detail["turns"])
    assert a.get("/api/tickets").json()["items"][0]["status"] == "open"
    assert any(u["active"] for u in a.get("/api/team").json()["items"] if u["id"] == data["admin_id"])


def test_ticket_owner_must_be_in_same_company(two_companies):
    app, a, b, data = two_companies
    b_user = b.get("/api/me").json()["user"]["id"]
    r = a.patch(f"/api/tickets/{data['ticket_id']}", json={"owner_id": b_user})
    assert r.status_code == 404


def test_mock_company_systems_are_separate(two_companies):
    app, a, b, data = two_companies
    a.post("/api/simulator/payments", json={"account_no": "100517", "amount": 180})
    a_bal = next(x for x in a.get("/api/simulator/accounts").json()["items"] if x["account_no"] == "100517")["balance"]
    b_bal = next(x for x in b.get("/api/simulator/accounts").json()["items"] if x["account_no"] == "100517")["balance"]
    assert a_bal == 0 and b_bal == 180
    assert b.get("/api/promises").json()["items"] == []


def test_live_updates_stay_within_company(two_companies):
    app, a, b, data = two_companies
    token_b = b.cookies.get("tumi_session")
    client = TestClient(app)
    with client.websocket_connect("/api/ws", headers={"cookie": f"tumi_session={token_b}"}) as ws:
        assert ws.receive_json()["type"] == "hello"
        sim_call(a)               # company A activity: must not reach B
        own = sim_call(b)         # company B activity: must reach B
        first = ws.receive_json()
        assert first["type"] == "call.started" and first["call"]["id"] == own

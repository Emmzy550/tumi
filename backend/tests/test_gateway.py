from datetime import timedelta

import pytest

from tumi.audit import AuditLog, mask_phone, redact, redact_text
from tumi.crm import MockCRM
from tumi.gateway import CallContext, PermissionGateway, Policy

from .conftest import TODAY


def make(phone="+260966000517", policy=None):
    crm = MockCRM(today=TODAY, seed=7)
    audit = AuditLog()
    gw = PermissionGateway(crm, policy or Policy(), audit, CallContext(caller_phone=phone), today=TODAY)
    return gw, crm, audit


def test_everything_denied_before_verification():
    gw, _, audit = make()
    assert not gw.get_account_summary().allowed
    assert not gw.find_pending_payment().allowed
    assert not gw.issue_unlock_code().allowed
    assert not gw.record_promise(100, TODAY, read_back_confirmed=True).allowed
    assert not gw.log_fault("broken panel").allowed
    assert all(not e.allowed and e.reason == "Caller not verified yet." for e in audit.entries)


def test_verify_requires_matching_phone():
    gw, _, _ = make(phone="+260970000000")
    d = gw.verify_caller("100517")
    assert not d.allowed and "does not match" in d.reason
    gw2, _, _ = make()
    assert not gw2.verify_caller("999999").allowed
    ok = gw2.verify_caller("100517")
    assert ok.allowed and ok.data["first_name"] == "Chanda"


def test_unlock_only_when_paid_up():
    gw, _, _ = make()
    gw.verify_caller("100517")
    d = gw.issue_unlock_code()
    assert not d.allowed and d.data["problem"] == "not_paid"
    assert "unlock only when paid up" in d.reason

    paid, _, _ = make(phone="+260971000234")
    paid.verify_caller("100234")
    d = paid.issue_unlock_code()
    assert d.allowed and len(d.data["code"]) == 14
    again = paid.issue_unlock_code()
    assert not again.allowed and again.data["problem"] == "limit"


def test_unlock_rule_cannot_be_switched_off():
    assert "cannot be turned off" in " ".join(Policy(unlock_only_when_paid_up=False).validate())


def test_promise_rules():
    gw, _, _ = make(policy=Policy(promise_window_days=7, min_part_payment=50))
    gw.verify_caller("100517")
    assert gw.check_promise_terms(20, None).data["problem"] == "amount"
    assert gw.check_promise_terms(100, TODAY + timedelta(days=8)).data["problem"] == "date"
    assert gw.check_promise_terms(100, TODAY - timedelta(days=1)).data["problem"] == "date"
    assert gw.check_promise_terms(100, TODAY + timedelta(days=7)).allowed
    # must be read back and confirmed first
    assert not gw.record_promise(100, TODAY + timedelta(days=2), read_back_confirmed=False).allowed
    saved = gw.record_promise(100, TODAY + timedelta(days=2), read_back_confirmed=True)
    assert saved.allowed and saved.data["crm_ref"].startswith("CRM-P-")
    limit = gw.record_promise(100, TODAY + timedelta(days=2), read_back_confirmed=True)
    assert not limit.allowed


def test_min_payment_capped_at_balance():
    # Balance K95 with a K150 minimum: paying the full balance is allowed.
    gw, _, _ = make(phone="+260977000842", policy=Policy(min_part_payment=150))
    gw.verify_caller("100842")
    assert gw.check_promise_terms(95, None).allowed


def test_payment_check_finds_pending_mobile_money():
    gw, _, _ = make()
    gw.verify_caller("100517")
    found = gw.find_pending_payment()
    assert found.data["payment"]["provider"] == "Airtel Money"
    opened = gw.open_payment_check(found.data["payment"]["ref"])
    assert opened.allowed
    assert not gw.open_payment_check(None).allowed  # per-call limit


def test_audit_is_redacted():
    gw, _, audit = make()
    gw.verify_caller("100517")
    gw.issue_unlock_code()
    text = repr([e.details for e in audit.entries]) + repr([e.reason for e in audit.entries])
    assert "100517" not in text
    assert "+260966000517" not in text
    assert "Chanda" not in text


def test_redaction_helpers():
    assert mask_phone("+260966000517") == "+260•••••••17"
    assert "1234-5678-9012" not in redact_text("code 1234-5678-9012")
    r = redact({"code": "1234-5678-9012", "account_no": "100517", "note": "call +260966000517"})
    assert r["code"] == "[redacted]" and r["account_no"].endswith("517") and "000517" not in r["note"]


@pytest.mark.parametrize("field,value", [
    ("promise_window_days", 0), ("min_part_payment", -1), ("max_promises_per_call", 9),
    ("low_confidence_threshold", 0.99),
])
def test_policy_validation(field, value):
    assert Policy(**{field: value}).validate()

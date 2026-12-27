from datetime import timedelta

from tumi.audit import AuditLog
from tumi.crm import MockCRM
from tumi.dialogue import FLOW_EDGES, FLOW_NODES, STEPS, Dialogue
from tumi.gateway import CallContext, PermissionGateway, Policy
from tumi.prompts import LINES, LineBook, LineOverride

from .conftest import TODAY


def call(phone="+260966000517", policy=None, lines=None):
    crm = MockCRM(today=TODAY, seed=3)
    audit = AuditLog()
    gw = PermissionGateway(crm, policy or Policy(), audit, CallContext(caller_phone=phone), today=TODAY)
    d = Dialogue(gw, lines or LineBook(), "Lusaka Solar Co.", today=TODAY)
    return d, audit, crm


def keys(result):
    return [line.key for line in result.lines]


def kinds(result):
    return [e.kind for e in result.events]


def test_greeting_introduces_tumi_in_nyanja():
    d, _, _ = call()
    r = d.start()
    assert keys(r) == ["greeting"]
    line = r.lines[0]
    assert "Ndine Tumi" in line.text or "ndine Tumi" in line.text
    assert "I'm Tumi" in line.gloss
    assert line.review_status == "draft"
    assert r.step == "verify"


def test_promise_flow_reads_back_before_saving():
    d, audit, _ = call()
    d.start()
    r = d.handle("Nambala yanga ndi 100517")
    assert keys(r) == ["verified"] and "Chanda" in r.lines[0].text
    r = d.handle("Ndilibe ndalama lero, nizalipila")
    assert keys(r) == ["promise_ask_amount"]
    r = d.handle("K100")
    assert keys(r) == ["promise_ask_date"]
    r = d.handle("pa Lachitatu")
    assert keys(r) == ["promise_read_back"]
    assert "K100" in r.lines[0].text and "Lachitatu 25 November" in r.lines[0].text
    assert not any(e.op == "record_promise" for e in audit.entries)  # nothing saved yet
    r = d.handle("Eya")
    assert keys(r) == ["promise_saved", "anything_else"]
    assert kinds(r) == ["promise_recorded"]
    ev = r.events[0].data
    assert ev["amount"] == 100 and ev["due"] == TODAY + timedelta(days=5)
    r = d.handle("Ayi, zikomo")
    assert keys(r) == ["goodbye"] and r.ended


def test_promise_no_restarts_and_correction():
    d, _, _ = call()
    d.start()
    d.handle("100517")
    d.handle("I will pay 100 tomorrow")
    r = d.handle("No, 150")
    assert keys(r) == ["promise_read_back"] and "K150" in r.lines[0].text
    r = d.handle("no")
    assert keys(r) == ["promise_restart"]


def test_promise_outside_rules_is_refused():
    d, _, _ = call(policy=Policy(promise_window_days=3, min_part_payment=50))
    d.start()
    d.handle("100517")
    d.handle("promise")
    r = d.handle("20 kwacha")
    assert keys(r) == ["promise_amount_too_low"] and "K50" in r.lines[0].text
    d.handle("60")
    r = d.handle("in 10 days")
    assert keys(r) == ["promise_date_invalid"]


def test_reported_payment_opens_check():
    d, _, _ = call()
    d.start()
    r = d.handle("100517. Ndalipira kale pa Airtel koma magetsi yazima")
    # the request made before verification is handled right after it
    assert keys(r) == ["payment_check_found", "anything_else"]
    assert "Airtel Money" in r.lines[0].gloss and "K180" in r.lines[0].gloss
    assert kinds(r) == ["verified", "payment_check_opened"]


def test_unlock_denied_when_owing_then_offers_promise():
    d, _, _ = call()
    d.start()
    d.handle("100517")
    r = d.handle("I need an unlock code")
    assert keys(r) == ["unlock_not_paid"] and "K180" in r.lines[0].text
    assert r.step == "offer_promise"
    r = d.handle("yes")
    assert keys(r) == ["promise_ask_amount"]


def test_unlock_code_masked_in_stored_text():
    d, _, _ = call(phone="+260971000234")
    d.start()
    d.handle("100234")
    r = d.handle("unlock code please")
    import re
    line = r.lines[0]
    assert line.key == "unlock_code"
    assert re.search(r"\d{4}-\d{4}-\d{4}", line.text)  # spoken to the caller
    assert not re.search(r"\d{4}-\d{4}-\d{4}", line.display_text)  # never stored
    assert "••••-" in line.display_text


def test_fault_is_read_back_then_logged():
    d, _, _ = call()
    d.start()
    d.handle("100517")
    r = d.handle("fault")
    assert keys(r) == ["fault_ask"]
    r = d.handle("The battery does not charge at night")
    assert keys(r) == ["fault_read_back"]
    r = d.handle("yes")
    assert keys(r) == ["fault_logged", "anything_else"] and kinds(r) == ["fault_logged"]


def test_handover_after_two_misunderstandings():
    d, audit, _ = call()
    d.start()
    d.handle("100517")
    r = d.handle("blah blah")
    assert keys(r) == ["not_understood"]
    r = d.handle("mmm what")
    assert keys(r) == ["handover"] and r.handed_over
    assert r.events[0].data["reason"] == "Two misunderstandings in a row."
    assert audit.entries[-1].op == "request_handover"
    assert d.handle("hello").lines == []  # the agent stays quiet after handing over


def test_handover_when_caller_asks():
    d, _, _ = call()
    d.start()
    r = d.handle("Ndifuna kulankhula ndi munthu")
    assert keys(r) == ["handover"] and r.events[0].data["reason"] == "Caller asked for a person."


def test_low_confidence_counts_as_misunderstanding():
    d, _, _ = call()
    d.start()
    r = d.handle("100517", confidence=0.3)
    assert keys(r) == ["not_heard"]
    r = d.handle("100517", confidence=0.2)
    assert keys(r) == ["handover"]


def test_failed_verification_twice_hands_over():
    d, _, _ = call(phone="+260970000999")
    d.start()
    assert keys(d.handle("100517")) == ["verify_failed"]
    r = d.handle("100517")
    assert keys(r) == ["handover"] and "verified" in r.events[0].data["reason"]


def test_replies_in_english_to_english_caller():
    d, _, _ = call()
    d.start()
    r = d.handle("Hello, my account number is 100517")
    assert r.lines[0].lang == "en" and r.lines[0].gloss is None


def test_turns_without_language_evidence_do_not_vote():
    d, _, _ = call(phone="+260955001106")
    d.start()
    d.handle("Mu zuhile, 101106")
    r = d.handle("mmm")
    d.handle("hmm ehh")
    assert d.language == "loz"
    assert r.caller_language == "loz"


def test_bemba_caller_gets_nyanja_until_bemba_lines_exist():
    d, _, _ = call()
    d.start()
    r = d.handle("Mwapoleni mukwai, 100517")
    assert r.lines[0].lang == "ny"
    book = LineBook({(line.key, "bem"): LineOverride(line.key, "bem", "BEM " + line.en) for line in LINES})
    d2, _, _ = call(lines=book)
    d2.start()
    r = d2.handle("Mwapoleni mukwai, 100517")
    assert r.lines[0].lang == "bem" and r.lines[0].text.startswith("BEM")


def test_agent_never_states_unverified_facts():
    """Every customer fact in agent speech must have come through an allowed gateway decision."""
    d, audit, crm = call()
    d.start()
    spoken = []
    for text in ["100517", "balance", "yes", "unlock", "no", "bye"]:
        spoken += [line.text for line in d.handle(text).lines]
    allowed_ops = {e.op for e in audit.entries if e.allowed}
    joined = " ".join(spoken)
    acct = crm.get_account("100517")
    assert "Chanda" in joined and "verify_caller" in allowed_ops
    assert "K180" in joined and "get_account_summary" in allowed_ops
    # nothing about other customers leaks
    for other in crm.list_accounts():
        if other.account_no != acct.account_no:
            assert other.first_name not in joined


def test_flow_definition_is_consistent():
    ids = {n["id"] for n in FLOW_NODES}
    assert ids == set(STEPS)
    for a, b, _ in FLOW_EDGES:
        assert a in ids and b in ids
    assert {line.step for line in LINES} <= ids

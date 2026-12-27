from datetime import date, timedelta

import pytest

from tumi.nlu import detect_language, parse_account_number, parse_amount, parse_date, understand

TODAY = date(2026, 11, 20)  # Friday


@pytest.mark.parametrize("text,lang", [
    ("Muli bwanji, ndalipira kale pa Airtel koma magetsi yazima", "ny"),
    ("Hello, I paid already but my light is off", "en"),
    ("Mwapoleni mukwai, natotela", "bem"),
    ("Mwabuka buti, twalumba", "toi"),
    ("Mu zuhile, nitumezi", "loz"),
    ("Nizalipila pa Friday", "ny"),
])
def test_detect_language(text, lang):
    assert detect_language(text) == lang


@pytest.mark.parametrize("text,amount", [
    ("K150", 150), ("ndidzalipira 200 kwacha", 200), ("one hundred and fifty", 150),
    ("I'll pay 1,200", 1200), ("on the 25th I will pay 80", 80), ("zana limodzi", 100),
    ("mazana awiri", 200), ("makumi asanu", 50),
    ("in 3 days I pay 60", 60),
])
def test_parse_amount(text, amount):
    assert parse_amount(text) == amount


def test_parse_amount_none():
    assert parse_amount("I don't know") is None


@pytest.mark.parametrize("text,expected", [
    ("lero", TODAY), ("mawa", TODAY + timedelta(days=1)), ("tomorrow", TODAY + timedelta(days=1)),
    ("mkucha", TODAY + timedelta(days=2)), ("in 3 days", TODAY + timedelta(days=3)),
    ("pa Lachitatu", date(2026, 11, 25)), ("on Friday", date(2026, 11, 27)),
    ("25/11", date(2026, 11, 25)), ("25th November", date(2026, 11, 25)),
    ("November 26", date(2026, 11, 26)), ("the 2nd", date(2026, 12, 2)),
    ("masiku asanu", TODAY + timedelta(days=5)),
])
def test_parse_date(text, expected):
    assert parse_date(text, TODAY) == expected


def test_parse_account_number_digit_by_digit():
    assert parse_account_number("one zero zero five one seven") == "100517"
    assert parse_account_number("nambala yanga ndi 1 0 0 5 1 7") == "100517"
    assert parse_account_number("12345") is None


@pytest.mark.parametrize("text,intent", [
    ("Ndalipira kale pa Airtel koma solar yazima", "payment_reported"),
    ("I want to speak to a person", "human"),
    ("Ndilibe ndalama, nizalipila Friday", "promise"),
    ("I need my unlock code", "unlock"),
    ("Battery yawonongeka, siikugwira ntchito", "fault"),
    ("What is my balance?", "account"),
    ("Eya", "yes"),
    ("Ayi", "no"),
    ("No thanks, bye", "goodbye"),
])
def test_intents(text, intent):
    assert understand(text, TODAY).intent == intent


def test_not_right_is_a_no():
    u = understand("That's not right", TODAY)
    assert u.has("no") and not u.has("yes")


def test_account_number_is_not_an_amount():
    u = understand("My account is 100842 and I will pay 50 tomorrow", TODAY)
    assert u.account_number == "100842"
    assert u.amount == 50
    assert u.date == TODAY + timedelta(days=1)

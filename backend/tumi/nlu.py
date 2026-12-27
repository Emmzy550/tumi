"""Understanding for Lusaka Nyanja mixed with English.

Rule-based on purpose: every decision is explainable and testable, and the
keyword lists are easy for native speakers to extend. Bemba, Tonga and Lozi
are recognised for language tagging; their intent vocabulary is a starting
point and needs native-speaker review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

# --- language detection ------------------------------------------------------

_LANG_MARKERS: dict[str, set[str]] = {
    "ny": {
        "muli", "bwanji", "ndili", "bwino", "zikomo", "chonde", "ndalipira", "nalipila",
        "ndalipila", "ndidzalipira", "nizalipila", "ndizalipira", "ndilipira", "ndalama",
        "yanga", "wanga", "langa", "yazima", "sikugwira", "siikugwira", "ntchito", "vuto",
        "lero", "mawa", "mkucha", "eya", "inde", "iyayi", "ayi", "chabwino", "munthu",
        "ndifuna", "ndikufuna", "nifuna", "ndithu", "kodi", "lonjezo", "akaunti", "ngongole",
        "masiku", "sabata", "tsalani", "pepani", "ndine", "ine", "koma", "nanga", "zingati",
        "yawonongeka", "lawonongeka", "magetsi", "tsegula", "ndatumiza", "natumiza", "ndipo",
        "lachisanu", "lolemba", "lachiwiri", "lachitatu", "lachinayi", "loweruka", "lamlungu",
    },
    "bem": {
        "mwapoleni", "shani", "natotela", "ndefwaya", "nalipila", "ukulipila", "ulupiya",
        "ifyo", "cinshi", "muli shani", "ee mukwai", "awe", "mukwai", "nshilefwaya", "nomba",
        "mailo", "lelo", "napapata", "bushe", "ndeefwaya",
    },
    "toi": {
        "mwabuka", "buti", "twalumba", "ndiyanda", "ndalipila", "mali", "kuli", "ndalumba",
        "inzya", "peepe", "sena", "mbuti", "ciindi", "jilo", "sunu",
    },
    "loz": {
        "zuhile", "cwañi", "cwani", "nitumezi", "itumezi", "nabata", "bata",
        "masheleñi", "masheleni", "kamita", "kacenu", "kamuso", "eni", "batili", "lumela",
    },
    "en": {
        "the", "my", "i", "is", "it", "please", "want", "paid", "pay", "payment", "code",
        "account", "balance", "money", "yes", "no", "hello", "thanks", "thank", "you",
        "broken", "working", "not", "will", "on", "friday", "monday", "tomorrow", "today",
        "speak", "person", "solar", "unlock", "promise", "fault", "help", "can", "how", "much",
        "what", "when", "have", "already", "sent", "light", "battery", "panel", "with", "and",
    },
}
# Words common to several languages count for each; English words are only a
# weak signal because Lusaka Nyanja freely borrows them.
_ENGLISH_WEIGHT = 0.6


def detect_language(text: str) -> str:
    """Best guess; Nyanja when nothing in the text points anywhere."""
    return detect_language_strict(text) or "ny"


def detect_language_strict(text: str) -> str | None:
    """The language the text shows evidence of, or None if it shows none."""
    tokens = tokenize(text)
    if not tokens:
        return None
    scores = {lang: 0.0 for lang in _LANG_MARKERS}
    for tok in tokens:
        for lang, markers in _LANG_MARKERS.items():
            if tok in markers:
                scores[lang] += _ENGLISH_WEIGHT if lang == "en" else 1.0
    local = max(("ny", "bem", "toi", "loz"), key=lambda lang: scores[lang])
    if scores[local] > 0:
        return local
    if scores["en"] > 0:
        return "en"
    return None


# --- tokenising and numbers ---------------------------------------------------

_TOKEN_RE = re.compile(r"[a-zñ']+|\d+(?:[.,]\d+)?", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text.lower())]


_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Nyanja
    "chimodzi": 1, "limodzi": 1, "ziwiri": 2, "awiri": 2, "zitatu": 3, "atatu": 3,
    "zinayi": 4, "anayi": 4, "zisanu": 5, "asanu": 5, "khumi": 10,
}
_SCALES = {"hundred": 100, "thousand": 1000}


def parse_amount(text: str) -> float | None:
    """Find a money amount: 'K150', '150 kwacha', 'one hundred and fifty'."""
    lowered = text.lower().replace(",", "")
    m = re.search(r"k\s?(\d+(?:\.\d{1,2})?)", lowered)
    if m:
        return float(m.group(1))
    for m in re.finditer(r"(?<![\d/-])(\d+(?:\.\d{1,2})?)(?![\d/-])", lowered):
        if _looks_like_date_number(lowered, m) or _follows_day_word(lowered, m):
            continue
        return float(m.group(1))
    return _words_to_number(tokenize(lowered))


def _follows_day_word(text: str, m: re.Match[str]) -> bool:
    before = text[max(0, m.start() - 8):m.start()]
    after = text[m.end():m.end() + 8]
    return bool(re.search(r"(the|pa|masiku)\s*$", before)) or bool(re.match(r"\s*days?\b", after))


def _looks_like_date_number(text: str, m: re.Match[str]) -> bool:
    after = text[m.end():m.end() + 12]
    return bool(re.match(r"\s*(st|nd|rd|th|/|-|\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))", after))


_NY_SCALES = {"zana": 100, "mazana": 100, "chikwi": 1000, "zikwi": 1000, "makumi": 10}


def _words_to_number(tokens: list[str]) -> float | None:
    total, current, seen = 0, 0, False
    skip = False
    for i, tok in enumerate(tokens):
        if skip:
            skip = False
            continue
        if tok in _NY_SCALES:
            # Nyanja puts the multiplier after the scale: "mazana awiri" = 200.
            scale = _NY_SCALES[tok]
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            if nxt in _UNITS and _UNITS[nxt] < 10:
                current += scale * _UNITS[nxt]
                skip = True
            else:
                current += scale
            seen = True
        elif tok in _UNITS:
            current += _UNITS[tok]
            seen = True
        elif tok in _SCALES:
            current = max(current, 1) * _SCALES[tok]
            if _SCALES[tok] >= 1000:
                total += current
                current = 0
            seen = True
        elif tok in ("and", "ndi", "na") and seen:
            continue
        elif seen:
            break
    if not seen:
        return None
    return float(total + current)


def parse_account_number(text: str) -> str | None:
    """Account numbers are 6 digits; callers often say them digit by digit."""
    digits_words = {
        "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
        "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    }
    out = []
    for tok in tokenize(text):
        if tok.isdigit():
            out.append(tok)
        elif tok in digits_words:
            out.append(digits_words[tok])
    joined = "".join(out)
    m = re.search(r"\d{6}", joined)
    return m.group(0) if m else None


# --- dates ---------------------------------------------------------------------

_WEEKDAYS = {
    "monday": 0, "mon": 0, "lolemba": 0,
    "tuesday": 1, "tue": 1, "lachiwiri": 1,
    "wednesday": 2, "wed": 2, "lachitatu": 2,
    "thursday": 3, "thu": 3, "lachinayi": 3,
    "friday": 4, "fri": 4, "lachisanu": 4,
    "saturday": 5, "sat": 5, "loweruka": 5,
    "sunday": 6, "sun": 6, "lamlungu": 6,
}
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def parse_date(text: str, today: date) -> date | None:
    lowered = text.lower()
    tokens = tokenize(lowered)
    tokset = set(tokens)

    if tokset & {"today", "lero", "lelo", "sunu", "kacenu"}:
        return today
    if "day after tomorrow" in lowered or "mkucha" in tokset:
        return today + timedelta(days=2)
    if tokset & {"tomorrow", "mawa", "mailo", "kamuso", "jilo"}:
        return today + timedelta(days=1)

    m = re.search(r"(?:in|after|pa|mu)?\s*(\d+|one|two|three|four|five|six|seven|ten)\s*(?:days|day|masiku)", lowered)
    if m:
        n = m.group(1)
        days = int(n) if n.isdigit() else _UNITS[n]
        return today + timedelta(days=days)
    m = re.search(r"masiku\s+(\d+|awiri|atatu|anayi|asanu)", lowered)
    if m:
        n = m.group(1)
        days = int(n) if n.isdigit() else _UNITS[n]
        return today + timedelta(days=days)
    if "next week" in lowered or "sabata yamawa" in lowered or "sabata ikubwera" in lowered:
        return today + timedelta(days=7)

    # 25/11 or 25-11 or 25/11/2026
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", lowered)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        if year < 100:
            year += 2000
        return _safe_date(year, month, day, today, roll=m.group(3) is None)
    # 25th november / november 25
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]{3})[a-z]*", lowered)
    if m and m.group(2) in _MONTHS:
        return _safe_date(today.year, _MONTHS[m.group(2)], int(m.group(1)), today, roll=True)
    m = re.search(r"\b([a-z]{3})[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", lowered)
    if m and m.group(1) in _MONTHS:
        return _safe_date(today.year, _MONTHS[m.group(1)], int(m.group(2)), today, roll=True)
    # "the 25th" / "pa 25"
    m = re.search(r"\b(?:the|pa)\s+(\d{1,2})(?:st|nd|rd|th)?\b", lowered)
    if m:
        day = int(m.group(1))
        month, year = today.month, today.year
        if day < today.day:
            month, year = (1, year + 1) if month == 12 else (month + 1, year)
        return _safe_date(year, month, day, today, roll=False)

    for tok in tokens:
        if tok in _WEEKDAYS:
            delta = (_WEEKDAYS[tok] - today.weekday()) % 7
            return today + timedelta(days=delta or 7)
    return None


def _safe_date(year: int, month: int, day: int, today: date, roll: bool) -> date | None:
    try:
        d = date(year, month, day)
    except ValueError:
        return None
    if roll and d < today:
        try:
            d = date(year + 1, month, day)
        except ValueError:
            return None
    return d


# --- intents -------------------------------------------------------------------

INTENTS = (
    "human", "payment_reported", "promise", "unlock", "fault", "account",
    "yes", "no", "goodbye", "greeting",
)

_INTENT_PHRASES: dict[str, tuple[str, ...]] = {
    "human": (
        "speak to a person", "speak to someone", "talk to a person", "real person", "human",
        "agent", "staff", "manager", "customer care", "munthu", "ofesi", "operator",
        "ndifuna kulankhula", "nifuna kukamba", "someone else",
    ),
    "payment_reported": (
        "i paid", "i have paid", "i've paid", "already paid", "ndalipira", "nalipila", "ndalipila",
        "sent money", "sent the money", "ndatumiza", "natumiza", "paid on airtel", "paid with airtel",
        "airtel money", "mtn money", "momo", "zamtel", "kwacha yanga", "payment not showing",
        "payment hasn't", "paid but",
    ),
    "promise": (
        "promise", "lonjezo", "ndidzalipira", "nizalipila", "ndizalipira", "ndilipira",
        "i will pay", "i'll pay", "pay later", "pay on", "pay next", "can i pay", "pay you",
        "ndalama zilibe", "ndilibe ndalama", "nilibe ndalama", "no money", "make a payment plan",
    ),
    "unlock": (
        "unlock", "code", "token", "yazima", "switched off", "switch on", "turned off", "locked",
        "tsegula", "kutsegula", "magetsi yazima", "light is off", "lights are off",
    ),
    "fault": (
        "broken", "fault", "not working", "isn't working", "doesn't work", "sikugwira",
        "siikugwira", "siyikugwira", "yawonongeka", "lawonongeka", "battery", "panel", "bulb",
        "won't charge", "not charging", "charging", "wire", "damaged", "faulty",
    ),
    "account": (
        "balance", "ngongole", "my account", "akaunti", "how much do i owe", "how much i owe",
        "zingati", "statement", "account status", "how many days",
    ),
    "yes": (
        "yes", "yeah", "yep", "eya", "inde", "ee", "correct", "that's right", "right",
        "chabwino", "ndithu", "ok", "okay", "sure", "ee mukwai", "inzya", "eni",
    ),
    "no": (
        "no", "nope", "ayi", "iyayi", "not right", "wrong", "incorrect", "awe", "peepe", "batili",
    ),
    "goodbye": (
        "bye", "goodbye", "tsalani", "that's all", "nothing else", "palibe", "no thanks",
        "no thank you", "ndatha", "that is all",
    ),
    "greeting": ("hello", "hi", "muli bwanji", "mwapoleni", "mwabuka buti", "mu zuhile", "good morning"),
}


@dataclass
class Understanding:
    text: str
    language: str
    intents: list[str] = field(default_factory=list)
    amount: float | None = None
    date: date | None = None
    account_number: str | None = None

    @property
    def intent(self) -> str | None:
        return self.intents[0] if self.intents else None

    def has(self, intent: str) -> bool:
        return intent in self.intents


def _contains(text: str, tokens: set[str], phrase: str) -> bool:
    if " " in phrase or "'" in phrase:
        return re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", text) is not None
    return phrase in tokens


def understand(text: str, today: date) -> Understanding:
    lowered = " ".join(text.lower().split())
    tokens = set(tokenize(lowered))
    found = [
        intent for intent in INTENTS
        if any(_contains(lowered, tokens, p) for p in _INTENT_PHRASES[intent])
    ]
    # "no money" is about paying later, not a refusal.
    if "promise" in found and "no" in found and ("no money" in lowered or "ndilibe" in lowered or "nilibe" in lowered):
        found.remove("no")
    # A bare "no thanks" closes the call rather than answering a question.
    if "goodbye" in found and "no" in found and ("no thanks" in lowered or "no thank you" in lowered):
        found.remove("no")
    # "not right", "that's wrong" are refusals even though they contain "right".
    if "no" in found and "yes" in found and re.search(r"\b(not right|incorrect|wrong|not correct)\b", lowered):
        found.remove("yes")
    # Saying "yes" and "no" together is ambiguous: drop both.
    if "yes" in found and "no" in found:
        found = [i for i in found if i not in ("yes", "no")]
    account = parse_account_number(lowered)
    # The account number is not an amount: look for money in the rest of the text.
    money_text = lowered.replace(account, " ") if account and account in lowered else lowered
    return Understanding(
        text=text,
        language=detect_language(text),
        intents=found,
        amount=parse_amount(money_text),
        date=parse_date(money_text, today),
        account_number=account,
    )

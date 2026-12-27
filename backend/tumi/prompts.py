"""Everything Tumi says, in one place.

Each line has a stable key, the call-flow step it belongs to, and text per
language. English is the source wording. The Nyanja lines are DRAFTS written
for Lusaka code-mixed Nyanja; they must be reviewed by a native speaker before
they are treated as final. Bemba, Tonga and Lozi lines start empty and are
written by the company's reviewers in the Conversation editor.

Placeholders in braces ({amount}, {date}, ...) are filled only with values
that came through the permission gateway, or from the company's own rules.
"""

from __future__ import annotations

import string
from dataclasses import dataclass, field
from datetime import date

LANGUAGES = {
    "ny": "Nyanja",
    "en": "English",
    "bem": "Bemba",
    "toi": "Tonga",
    "loz": "Lozi",
}
LOCAL_LANGUAGES = ("ny", "bem", "toi", "loz")

REVIEW_DRAFT = "draft"
REVIEW_REVIEWED = "reviewed"
REVIEW_RECORDED = "recorded"
REVIEW_STATUSES = (REVIEW_DRAFT, REVIEW_REVIEWED, REVIEW_RECORDED)


@dataclass(frozen=True)
class Line:
    key: str
    step: str
    en: str
    ny: str
    note: str = ""

    def placeholders(self) -> set[str]:
        names: set[str] = set()
        for text in (self.en, self.ny):
            for _, name, _, _ in string.Formatter().parse(text):
                if name:
                    names.add(name)
        return names


LINES: tuple[Line, ...] = (
    Line(
        "greeting", "greeting",
        en="Hello, I'm Tumi from {company}. This call may be recorded to run and improve our service. Please tell me your account number.",
        ny="Muli bwanji, ndine Tumi wa ku {company}. Foni iyi ingajambulidwe kuti tiyendetse ndi kukonza service yathu. Chonde ndiuzeni nambala ya akaunti yanu.",
        note="First line of every call. Includes the recording notice.",
    ),
    Line(
        "verify_retry", "verify",
        en="Sorry, I didn't catch the account number. Please say it again, one digit at a time.",
        ny="Pepani, sindinamve bwino nambala ya akaunti. Chonde nenaninso, nambala imodzi imodzi.",
    ),
    Line(
        "verify_failed", "verify",
        en="I couldn't match that account to this phone number. Please say the account number again.",
        ny="Sindinathe kufananiza akaunti imeneyo ndi nambala ya foni iyi. Chonde nenaninso nambala ya akaunti.",
    ),
    Line(
        "verified", "menu",
        en="Thank you, {first_name}. How can I help today? You can ask about your account, a payment, an unlock code, or a fault.",
        ny="Zikomo, a {first_name}. Ndingakuthandizeni bwanji lero? Mungafunse za akaunti, malipiro, code yotsegulira, kapena vuto la solar.",
    ),
    Line(
        "account_owing", "account",
        en="Your account has a balance of K{balance}. Your power is paid until {paid_until}.",
        ny="Akaunti yanu ili ndi balance ya K{balance}. Magetsi anu analipiridwa mpaka {paid_until}.",
    ),
    Line(
        "account_paid_up", "account",
        en="Your account is paid up. Your power is paid until {paid_until}.",
        ny="Akaunti yanu ndi yolipiridwa yonse. Magetsi anu analipiridwa mpaka {paid_until}.",
    ),
    Line(
        "promise_ask_amount", "promise_amount",
        en="How much will you pay, in kwacha?",
        ny="Mudzalipira ndalama zingati, mu kwacha?",
    ),
    Line(
        "promise_amount_too_low", "promise_amount",
        en="The smallest part-payment we can accept is K{min_amount}. How much will you pay?",
        ny="Ndalama zochepa zomwe tingalandire ndi K{min_amount}. Mudzalipira zingati?",
    ),
    Line(
        "promise_ask_date", "promise_date",
        en="On what day will you pay? It must be within {window} days.",
        ny="Mudzalipira tsiku liti? Liyenera kukhala mkati mwa masiku {window}.",
    ),
    Line(
        "promise_date_invalid", "promise_date",
        en="That date is outside the {window} days we allow. Please choose a day between today and {last_day}.",
        ny="Tsiku limenelo ndi kunja kwa masiku {window}. Chonde sankhani tsiku kuyambira lero mpaka {last_day}.",
    ),
    Line(
        "promise_read_back", "promise_confirm",
        en="Let me read that back: you will pay K{amount} on {date}. Is that right? Please say yes or no.",
        ny="Ndiwerengenso: mudzalipira K{amount} pa {date}. Kodi ndi zolondola? Nenani eya kapena ayi.",
        note="Must be spoken before any promise is saved.",
    ),
    Line(
        "promise_saved", "promise_confirm",
        en="Thank you. Your promise is recorded: K{amount} on {date}. The reference is {ref}.",
        ny="Zikomo. Lonjezo lanu lalembedwa: K{amount} pa {date}. Nambala yake ndi {ref}.",
    ),
    Line(
        "promise_restart", "promise_amount",
        en="Okay, I have not recorded it. Let's try again. How much will you pay?",
        ny="Chabwino, sindinalembe. Tiyeni tiyesenso. Mudzalipira ndalama zingati?",
    ),
    Line(
        "promise_not_allowed", "menu",
        en="I can't record another promise on this call. A member of staff can help with that.",
        ny="Sindingalembe lonjezo lina pa foni iyi. Munthu wa ku ofesi angakuthandizeni pamenepo.",
    ),
    Line(
        "payment_check_found", "payment_check",
        en="I can see a payment of K{amount} from {provider} on {date} that has not reached your account yet. I've opened a payment check, reference {ref}.",
        ny="Ndikuona malipiro a K{amount} kuchokera ku {provider} pa {date} omwe sanafike pa akaunti yanu. Ndatsegula cheke ya malipiro, nambala {ref}.",
    ),
    Line(
        "payment_check_none", "payment_check",
        en="I can't see a pending payment on your account. I've opened a payment check so our team can look for it, reference {ref}.",
        ny="Sindikuona malipiro odikira pa akaunti yanu. Ndatsegula cheke kuti a ku ofesi ayang'ane, nambala {ref}.",
    ),
    Line(
        "payment_check_not_allowed", "menu",
        en="A payment check is already open from this call.",
        ny="Cheke ya malipiro yatsegulidwa kale pa foni iyi.",
    ),
    Line(
        "unlock_code", "unlock",
        en="Your account is paid up. Your unlock code is {code}. I'll repeat it: {code}.",
        ny="Akaunti yanu ndi yolipiridwa. Code yanu yotsegulira ndi {code}. Ndibwereza: {code}.",
        note="Only reachable after the gateway confirms the account is paid up.",
    ),
    Line(
        "unlock_not_paid", "unlock",
        en="I can't give an unlock code because the account isn't paid up. The balance is K{balance}. Would you like to make a promise to pay?",
        ny="Sindingakupatseni code chifukwa akaunti sinalipiridwe yonse. Balance ndi K{balance}. Mukufuna kulonjeza kulipira?",
    ),
    Line(
        "unlock_not_allowed", "menu",
        en="An unlock code has already been given on this call.",
        ny="Code yotsegulira yaperekedwa kale pa foni iyi.",
    ),
    Line(
        "fault_ask", "fault",
        en="Please tell me what is wrong with your solar system.",
        ny="Chonde ndiuzeni vuto lomwe solar yanu ili nalo.",
    ),
    Line(
        "fault_read_back", "fault_confirm",
        en="I heard: “{summary}”. Shall I log this fault? Please say yes or no.",
        ny="Ndamva: “{summary}”. Ndilembe vutoli? Nenani eya kapena ayi.",
    ),
    Line(
        "fault_logged", "fault_confirm",
        en="Your fault is logged, reference {ref}. A technician will contact you.",
        ny="Vuto lanu lalembedwa, nambala {ref}. Katswiri adzakuyimbirani.",
    ),
    Line(
        "anything_else", "menu",
        en="Is there anything else I can help with?",
        ny="Pali china chomwe ndingakuthandizeni?",
    ),
    Line(
        "menu_prompt", "menu",
        en="What can I help with? You can ask about your account, a payment, an unlock code, or a fault.",
        ny="Ndingakuthandizeni ndi chiyani? Mungafunse za akaunti, malipiro, code yotsegulira, kapena vuto la solar.",
    ),
    Line(
        "offer_promise_declined", "menu",
        en="Okay. Is there anything else I can help with?",
        ny="Chabwino. Pali china chomwe ndingakuthandizeni?",
    ),
    Line(
        "not_understood", "menu",
        en="Sorry, I didn't understand. Please say it again.",
        ny="Pepani, sindinamvetse. Chonde nenaninso.",
    ),
    Line(
        "not_heard", "menu",
        en="Sorry, I didn't hear that clearly. Please say it again.",
        ny="Pepani, sindinamve bwino. Chonde nenaninso.",
    ),
    Line(
        "handover", "handover",
        en="I'm passing you to a member of our staff now. Please stay on the line.",
        ny="Ndikupatsirani kwa munthu wa ku ofesi tsopano. Chonde dikirani pa foni.",
    ),
    Line(
        "goodbye", "closing",
        en="Thank you for calling {company}. Goodbye.",
        ny="Zikomo poyimba ku {company}. Tsalani bwino.",
    ),
)

LINES_BY_KEY: dict[str, Line] = {line.key: line for line in LINES}

# Nyanja weekday names (Lusaka usage keeps English month names).
NY_WEEKDAYS = ("Lolemba", "Lachiwiri", "Lachitatu", "Lachinayi", "Lachisanu", "Loweruka", "Lamlungu")
EN_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")


def format_date(d: date, lang: str) -> str:
    weekdays = NY_WEEKDAYS if lang == "ny" else EN_WEEKDAYS
    return f"{weekdays[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"


def format_amount(value: float) -> str:
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


@dataclass
class LineOverride:
    key: str
    lang: str
    text: str
    status: str = REVIEW_DRAFT


@dataclass
class LineBook:
    """Default lines merged with a company's edited lines."""

    overrides: dict[tuple[str, str], LineOverride] = field(default_factory=dict)

    def text(self, key: str, lang: str) -> str | None:
        ov = self.overrides.get((key, lang))
        if ov is not None and ov.text.strip():
            return ov.text
        line = LINES_BY_KEY[key]
        if lang == "en":
            return line.en
        if lang == "ny":
            return line.ny
        return None

    def status(self, key: str, lang: str) -> str | None:
        if lang == "en":
            return None
        ov = self.overrides.get((key, lang))
        if ov is not None:
            return ov.status
        return REVIEW_DRAFT if self.text(key, lang) else None

    def has_language(self, lang: str) -> bool:
        return all(self.text(line.key, lang) for line in LINES)

    def render(self, key: str, lang: str, slots: dict[str, object]) -> "Rendered":
        """Render a line in `lang`, falling back to Nyanja, with English gloss."""
        spoken_lang = lang if self.text(key, lang) else "ny"
        source = _fill(self.text(key, spoken_lang) or "", spoken_lang, slots)
        gloss = None if spoken_lang == "en" else _fill(self.text(key, "en") or "", "en", slots)
        return Rendered(
            key=key,
            lang=spoken_lang,
            text=source,
            gloss=gloss,
            review_status=self.status(key, spoken_lang),
        )


@dataclass(frozen=True)
class Rendered:
    key: str
    lang: str
    text: str
    gloss: str | None
    review_status: str | None


def _fill(template: str, lang: str, slots: dict[str, object]) -> str:
    values: dict[str, str] = {}
    for name, value in slots.items():
        if isinstance(value, date):
            values[name] = format_date(value, lang)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            values[name] = format_amount(value)
        else:
            values[name] = str(value)
    return template.format_map(_StrictSlots(values))


class _StrictSlots(dict):
    def __missing__(self, key: str) -> str:  # pragma: no cover - guarded by tests
        raise KeyError(f"Missing slot {key!r} for prompt")

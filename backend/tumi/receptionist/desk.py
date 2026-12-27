"""The service business's own system: customers, visit slots, bookings.

`MockServiceDesk` is a labelled stand-in for a plumbing and heating company,
in the same spirit as `tumi.crm.MockCRM`: a handful of made-up customers and
a simple technician calendar, so the product runs end to end without a real
field-service system. Its state is exported and restored so bookings survive
restarts.

Triage is rule-based on purpose. Deciding that a call is an emergency is a
safety decision, so it is made by rules staff can read and test, not by the
language model.
"""

from __future__ import annotations

import copy
import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

TRADES = {"plumbing": "Plumbing", "hvac": "Heating and cooling"}

# Two-hour arrival windows, start hour and end hour, Monday to Saturday.
WINDOWS: tuple[tuple[int, int], ...] = ((8, 10), (10, 12), (13, 15), (15, 17))
WORKING_WEEKDAYS = {0, 1, 2, 3, 4, 5}
# A same-day window is only offered if it starts at least this long from now.
SAME_DAY_NOTICE = timedelta(hours=2)
LOOKAHEAD_DAYS = 14

EMERGENCY = "emergency"
URGENT = "urgent"
ROUTINE = "routine"

SAFETY_GAS = (
    "Tell the caller to leave the building now, not to use switches, flames or phones inside, "
    "and to call their gas company's emergency line or the emergency services from outside. "
    "Then hand the call to staff."
)
SAFETY_ELECTRICAL = (
    "Tell the caller to switch the unit off at the breaker if it is safe to reach, keep away from it, "
    "and call the emergency services if there is smoke or fire. Then hand the call to staff."
)
SAFETY_WATER = (
    "Tell the caller to turn off the main water shut-off valve if they can reach it safely. "
    "Then hand the call to staff so a technician can be sent."
)

# (level, reason shown to staff, safety guidance or None, patterns)
_TRIAGE_RULES: tuple[tuple[str, str, str | None, tuple[str, ...]], ...] = (
    (EMERGENCY, "Possible gas leak or carbon monoxide", SAFETY_GAS, (
        r"\bgas (leak|smell)\b", r"\bsmell(s|ing)? (of )?gas\b", r"\bcarbon monoxide\b",
        r"\bco (alarm|detector)\b", r"\bmonoxide\b",
    )),
    (EMERGENCY, "Sparks, smoke or burning smell from equipment", SAFETY_ELECTRICAL, (
        r"\bspark(s|ing)?\b", r"\bsmok(e|ing)\b", r"\bburning smell\b", r"\bon fire\b", r"\bcaught fire\b",
    )),
    (EMERGENCY, "Uncontrolled water or sewage", SAFETY_WATER, (
        r"\bburst\b", r"\bflood(ed|ing|s)?\b", r"\bwater everywhere\b", r"\bgushing\b", r"\bpouring\b",
        r"\bsewage\b", r"\bsewer (back|is back)", r"\bceiling (is )?(leaking|dripping|collapsing)\b",
    )),
    (EMERGENCY, "No heating with a vulnerable person or freezing conditions", None, (
        r"\bno heat(ing)?\b.*\b(baby|infant|newborn|elderly|freezing|below zero)\b",
        r"\b(baby|infant|newborn|elderly|freezing|below zero)\b.*\bno heat(ing)?\b",
        r"\bpipes? (are |is |have )?(frozen|froze)\b",
    )),
    (URGENT, "No heating", None, (r"\bno heat(ing)?\b", r"\bfurnace\b.*\b(not working|won'?t|dead|stopped|broken)\b",
                                 r"\bheat(er|ing)? (is )?(not working|out|broken|stopped)\b")),
    (URGENT, "No cooling", None, (r"\bno (cooling|air|a/?c)\b", r"\ba/?c\b.*\b(not working|won'?t|dead|stopped|broken|out)\b",
                                 r"\bair condition(er|ing)\b.*\b(not working|won'?t|dead|stopped|broken|out)\b")),
    (URGENT, "No hot water", None, (r"\bno hot water\b", r"\bwater heater\b.*\b(leak|not working|broken|out|cold)\w*\b")),
    (URGENT, "Active leak", None, (r"\bleak(s|ing|ed)?\b",)),
    (URGENT, "Blocked drain or toilet", None, (r"\b(toilet|drain|sink|shower)\b.*\b(overflow\w*|backed up|backing up|blocked|clogged|won'?t (flush|drain))\b",
                                              r"\b(overflow\w*|backed up|backing up|blocked|clogged)\b.*\b(toilet|drain|sink|shower)\b")),
)

_HVAC_WORDS = re.compile(r"\b(heat\w*|furnace|boiler|a/?c|air condition\w*|cooling|thermostat|hvac|vent\w*|duct\w*|radiator)\b")
_PLUMBING_WORDS = re.compile(r"\b(pipe\w*|leak\w*|drain\w*|toilet|sink|tap|faucet|water heater|hot water|sewer|sewage|shower|plumb\w*)\b")


@dataclass(frozen=True)
class Triage:
    level: str
    reason: str
    safety: str | None
    trade: str | None

    @property
    def is_emergency(self) -> bool:
        return self.level == EMERGENCY


def guess_trade(problem: str) -> str | None:
    text = problem.lower()
    hvac, plumbing = bool(_HVAC_WORDS.search(text)), bool(_PLUMBING_WORDS.search(text))
    if "water heater" in text or "hot water" in text:
        return "plumbing"
    if hvac and not plumbing:
        return "hvac"
    if plumbing and not hvac:
        return "plumbing"
    return None


def triage(problem: str) -> Triage:
    """Emergency, urgent or routine, from the caller's own description."""
    text = " ".join(problem.lower().split())
    for level, reason, safety, patterns in _TRIAGE_RULES:
        if any(re.search(p, text) for p in patterns):
            return Triage(level, reason, safety, guess_trade(text))
    return Triage(ROUTINE, "No urgent signs in the description", None, guess_trade(text))


@dataclass(frozen=True)
class Slot:
    slot_id: str
    trade: str
    day: date
    start_hour: int
    end_hour: int

    @property
    def spoken(self) -> str:
        return f"{self.day.strftime('%A')} {self.day.day} {self.day.strftime('%B')}, between {_hour(self.start_hour)} and {_hour(self.end_hour)}"


def _hour(h: int) -> str:
    suffix = "am" if h < 12 else "pm"
    return f"{h if h <= 12 else h - 12} {suffix}"


def parse_slot_id(slot_id: str) -> Slot | None:
    m = re.fullmatch(r"(plumbing|hvac)-(\d{4}-\d{2}-\d{2})-(\d{2})", slot_id.strip().lower())
    if not m:
        return None
    try:
        day = date.fromisoformat(m.group(2))
    except ValueError:
        return None
    start = int(m.group(3))
    for s, e in WINDOWS:
        if s == start and day.weekday() in WORKING_WEEKDAYS:
            return Slot(f"{m.group(1)}-{day.isoformat()}-{start:02d}", m.group(1), day, s, e)
    return None


def digits(phone: str | None) -> str:
    return re.sub(r"\D", "", phone or "")


def _demo_customers() -> dict[str, dict[str, Any]]:
    # Made-up people on reserved 555 numbers. Mock mode only, labelled "Mock data".
    rows = [
        ("+13125550142", "Dana Whitfield", "2218 Maple Street", "Annual furnace service"),
        ("+13125550167", "Marcus Oyelaran", "905 Lakeview Avenue, Apt 3", "Kitchen drain cleared"),
        ("+13125550193", "Priya Raman", "47 Orchard Lane", "Water heater replaced"),
        ("+13125550118", "Tom Becker", "1630 Harbor Road", "Air conditioner tune-up"),
    ]
    return {digits(p): {"name": n, "phone": p, "address": a, "last_service": s} for p, n, a, s in rows}


class DeskError(Exception):
    pass


class MockServiceDesk:
    """In-memory stand-in for a plumbing and heating company's system. Mock data only."""

    is_mock = True

    def __init__(self, state: dict[str, Any] | None = None):
        self._state: dict[str, Any] = copy.deepcopy(state) if state else {
            "customers": _demo_customers(), "bookings": [], "requests": [],
        }

    def export_state(self) -> dict[str, Any]:
        return copy.deepcopy(self._state)

    # --- reads ---------------------------------------------------------------
    def find_customer(self, phone: str | None) -> dict[str, Any] | None:
        d = digits(phone)
        if len(d) < 7:
            return None
        for key, customer in self._state["customers"].items():
            if key == d or key.endswith(d[-10:]) and len(d) >= 10:
                return dict(customer)
        return None

    def bookings(self) -> list[dict[str, Any]]:
        return [dict(b) for b in self._state["bookings"]]

    def booking_for_call(self, call_id: str, slot_id: str) -> dict[str, Any] | None:
        for b in self._state["bookings"]:
            if b["call_id"] == call_id and b["slot_id"] == slot_id:
                return dict(b)
        return None

    def is_free(self, slot: Slot, now: datetime) -> bool:
        if slot.day.weekday() not in WORKING_WEEKDAYS:
            return False
        start = datetime.combine(slot.day, datetime.min.time(), tzinfo=now.tzinfo).replace(hour=slot.start_hour)
        if start < now + SAME_DAY_NOTICE or slot.day > now.date() + timedelta(days=LOOKAHEAD_DAYS):
            return False
        return all(b["slot_id"] != slot.slot_id for b in self._state["bookings"])

    def available_slots(self, trade: str, now: datetime, *, earliest: date | None = None, limit: int = 3) -> list[Slot]:
        if trade not in TRADES:
            raise DeskError("Unknown service type.")
        day = max(earliest or now.date(), now.date())
        last = now.date() + timedelta(days=LOOKAHEAD_DAYS)
        out: list[Slot] = []
        while day <= last and len(out) < limit:
            for s, e in WINDOWS:
                slot = Slot(f"{trade}-{day.isoformat()}-{s:02d}", trade, day, s, e)
                if self.is_free(slot, now):
                    out.append(slot)
                    if len(out) == limit:
                        break
            day += timedelta(days=1)
        return out

    # --- writes --------------------------------------------------------------
    def book(self, slot: Slot, now: datetime, *, call_id: str, name: str, address: str, problem: str,
             phone: str | None) -> dict[str, Any]:
        if not self.is_free(slot, now):
            raise DeskError("That time is no longer available.")
        booking = {
            "ref": f"VIS-{secrets.token_hex(3).upper()}", "slot_id": slot.slot_id, "trade": slot.trade,
            "day": slot.day.isoformat(), "window": f"{slot.start_hour:02d}:00-{slot.end_hour:02d}:00",
            "name": name, "address": address, "problem": problem, "call_id": call_id,
        }
        self._state["bookings"].append(booking)
        d = digits(phone)
        if d and d not in self._state["customers"]:
            self._state["customers"][d] = {"name": name, "phone": phone, "address": address,
                                           "last_service": "New customer"}
        return dict(booking)

    def log_request(self, *, call_id: str, level: str, problem: str, name: str | None, address: str | None) -> str:
        ref = f"REQ-{secrets.token_hex(3).upper()}"
        self._state["requests"].append({"ref": ref, "call_id": call_id, "level": level, "problem": problem,
                                        "name": name, "address": address})
        return ref

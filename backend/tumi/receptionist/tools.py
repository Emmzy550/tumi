"""The custom functions to add to the Retell agent, and its prompt.

    python -m tumi.receptionist.tools --base-url https://your-host

prints each function's name, URL, description and parameters, ready to paste
into Retell (Agent › Functions › Custom function). Leave "Payload: args only"
off, so Tumi receives the call details with each request.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from .service import OPERATIONS

TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_caller",
        "description": "Check whether the caller's phone number belongs to an existing customer. Call once at the start of every call.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "triage_problem",
        "description": "Rate how urgent the caller's problem is (emergency, urgent or routine) and get safety instructions. Call as soon as the caller has described the problem, before offering any visit.",
        "parameters": {"type": "object", "required": ["problem"], "properties": {
            "problem": {"type": "string", "description": "The problem in the caller's own words."}}},
    },
    {
        "name": "check_availability",
        "description": "Get the next open visit times for a technician.",
        "parameters": {"type": "object", "required": ["service_type"], "properties": {
            "service_type": {"type": "string", "enum": ["plumbing", "hvac"], "description": "plumbing, or hvac for heating and cooling."},
            "earliest_date": {"type": "string", "description": "Optional. Earliest day the caller wants, as YYYY-MM-DD."}}},
    },
    {
        "name": "book_visit",
        "description": "Book a technician visit in a time returned by check_availability. Only call after the caller has chosen a time and confirmed their name and address.",
        "parameters": {"type": "object", "required": ["slot_id", "name", "address", "problem"], "properties": {
            "slot_id": {"type": "string", "description": "The slot_id of the chosen time, exactly as returned by check_availability."},
            "name": {"type": "string", "description": "The caller's full name."},
            "address": {"type": "string", "description": "The full service address, as confirmed by the caller."},
            "problem": {"type": "string", "description": "The problem in the caller's own words."}}},
    },
    {
        "name": "log_service_request",
        "description": "Log a request for staff to call the caller back, when no visit time suits or the caller only wants a callback or a quote.",
        "parameters": {"type": "object", "required": ["problem"], "properties": {
            "problem": {"type": "string", "description": "What the caller needs, in their own words."},
            "name": {"type": "string", "description": "The caller's name, if given."},
            "address": {"type": "string", "description": "The service address, if given."},
            "callback_number": {"type": "string", "description": "A different number to call back on, if the caller gave one."}}},
    },
    {
        "name": "request_handover",
        "description": "Put the call in the staff handover queue. Use when the caller asks for a person, is upset, or asks about anything you cannot answer.",
        "parameters": {"type": "object", "required": ["reason"], "properties": {
            "reason": {"type": "string", "description": "One sentence on why staff are needed."}}},
    },
]

AGENT_PROMPT = """\
You are Tumi, the phone receptionist for {company}, a plumbing, heating and cooling company.
You answer calls, find out what the caller needs, and book a technician visit or pass the call to staff.

How to speak
- Short, warm, plain sentences. One question at a time. Never read out IDs such as slot_id.
- Say at the start that the call may be recorded.

What to do on every call
1. Call lookup_caller before your first question about who they are.
2. Ask what the problem is. As soon as they describe it, call triage_problem.
3. If the result is an emergency: give the safety instructions exactly as returned, do not offer a booking,
   and transfer the call to staff or tell the caller staff will ring straight back.
4. Otherwise call check_availability, offer the times returned, and let the caller choose.
5. Confirm the caller's full name and full service address, then call book_visit.
6. Read back the day and time window and the booking reference.
7. If no time suits, or they only want a quote or a callback, call log_service_request.

Rules
- Only state facts that a function returned: customer names, addresses, visit times, references.
  If you do not have it from a function, say you will have staff confirm it.
- Never quote a price, diagnose a fault, or tell the caller how to repair anything.
  The only instructions you may give are safety instructions returned by a function.
- If the caller asks for a person, is upset, or you are unsure twice in a row, call request_handover.
- If a function fails, apologise, call request_handover, and offer to take a message.
"""


def tool_specs(base_url: str) -> list[dict[str, Any]]:
    base = base_url.rstrip("/")
    return [{**tool, "url": f"{base}/retell/functions/{tool['name']}", "method": "POST"} for tool in TOOLS]


assert {t["name"] for t in TOOLS} == set(OPERATIONS), "TOOLS and OPERATIONS must list the same functions"


def main() -> None:  # pragma: no cover - CLI
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", required=True, help="Public HTTPS address of this server")
    parser.add_argument("--company", default="Northside Plumbing & Heating")
    args = parser.parse_args()
    print(f"Webhook URL: {args.base_url.rstrip('/')}/retell/webhook\n")
    print("Custom functions:\n" + json.dumps(tool_specs(args.base_url), indent=2))
    print("\nAgent prompt:\n" + AGENT_PROMPT.format(company=args.company))


if __name__ == "__main__":  # pragma: no cover
    main()

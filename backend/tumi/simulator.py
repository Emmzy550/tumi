"""Talk to Tumi by typing, with the mock company system.

    python -m tumi.simulator --caller +260966000517

The same flow runs inside the web app (Simulator page), where calls are
stored and appear in Call history and Live calls.
"""

from __future__ import annotations

import argparse

from .audit import AuditLog
from .crm import MockCRM
from .dialogue import Dialogue, TurnResult
from .gateway import CallContext, PermissionGateway, Policy
from .prompts import LineBook


def build(caller_phone: str, company: str = "Lusaka Solar Co. (Mock)", crm: MockCRM | None = None,
          policy: Policy | None = None) -> tuple[Dialogue, AuditLog]:
    crm = crm or MockCRM()
    audit = AuditLog()
    gw = PermissionGateway(crm, policy or Policy(), audit, CallContext(caller_phone=caller_phone))
    return Dialogue(gw, LineBook(), company), audit


def _print(result: TurnResult) -> None:
    for line in result.lines:
        draft = " [draft]" if line.review_status == "draft" else ""
        print(f"  Tumi ({line.lang}){draft}: {line.display_text}")
        if line.display_gloss:
            print(f"        (en): {line.display_gloss}")
    for event in result.events:
        print(f"  * {event.kind} {event.data if event.kind != 'payment_check_opened' else ''}")


def main() -> None:  # pragma: no cover - interactive
    parser = argparse.ArgumentParser(description=__doc__)
    crm = MockCRM()
    accounts = crm.list_accounts()
    parser.add_argument("--caller", default=accounts[1].phone, help="Caller phone number (mock accounts below)")
    args = parser.parse_args()
    print("Mock accounts (made-up demo data):")
    for a in accounts:
        print(f"  {a.account_no}  {a.phone}  balance K{a.balance:g}  {a.name}")
    dialogue, audit = build(args.caller, crm=crm)
    _print(dialogue.start())
    while not (dialogue.ended or dialogue.handed_over):
        try:
            text = input("You: ")
        except (EOFError, KeyboardInterrupt):
            break
        _print(dialogue.handle(text))
    print("\nGateway decisions:")
    for e in audit.entries:
        print(f"  {'ALLOWED' if e.allowed else 'DENIED '} {e.op}: {e.reason}")


if __name__ == "__main__":  # pragma: no cover
    main()

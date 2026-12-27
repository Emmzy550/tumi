"""Create an Admin for a company (the first sign-in for a new company).

    python -m tumi.create_admin

Asks for the company name, the Admin's email and a password. The password is
typed hidden, must be at least 10 characters, and is stored only as a salted
hash. If the company already exists, the Admin is added to it.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import Callable

from sqlalchemy import select

from .auth import find_user_by_email, password_problem
from .calls import record_audit
from .config import load_settings
from .db import Company, Database, User
from .seed import create_company, create_user


class AdminError(ValueError):
    pass


def create_admin(db, company_name: str, email: str, password: str, name: str | None = None) -> User:
    company_name = " ".join(company_name.split())
    email = email.strip().lower()
    if not company_name:
        raise AdminError("Enter the company name.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise AdminError("Enter a valid email address.")
    if (problem := password_problem(password)) is not None:
        raise AdminError(problem)
    if find_user_by_email(db, email) is not None:
        raise AdminError("That email is already in use.")
    company = db.scalar(select(Company).where(Company.name == company_name)) or create_company(db, company_name)
    display = (name or email.split("@")[0].replace(".", " ").title()).strip() or "Admin"
    user = create_user(db, company, email, display, "admin", password)
    db.flush()
    record_audit(db, company.id, kind="team", op="member_added", actor_name="Command line",
                 summary=f"{display} was added as Admin from the command line.")
    db.commit()
    return user


def _ask_password(getpass_fn: Callable[[str], str], tries: int = 3) -> str:
    for _ in range(tries):
        first = getpass_fn("Password (at least 10 characters, hidden): ")
        if (problem := password_problem(first)) is not None:
            print(problem)
            continue
        if getpass_fn("Type the password again: ") != first:
            print("The passwords don't match. Try again.")
            continue
        return first
    raise AdminError("No password set.")


def main(argv: list[str] | None = None, input_fn: Callable[[str], str] = input,
         getpass_fn: Callable[[str], str] = getpass.getpass, database: Database | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--company", help="Company name (asked if not given)")
    parser.add_argument("--email", help="Admin email (asked if not given)")
    parser.add_argument("--name", help="Admin's name (defaults to the part of the email before @)")
    args = parser.parse_args(argv)

    if database is None:
        settings = load_settings()
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        database = Database(settings.database_url)
    database.create_all()
    db = database.SessionLocal()
    try:
        company = args.company or input_fn("Company name: ")
        email = args.email or input_fn("Admin email: ")
        password = _ask_password(getpass_fn)
        user = create_admin(db, company, email, password, args.name)
    except (AdminError, KeyboardInterrupt, EOFError) as exc:
        print(f"Admin not created. {exc}" if str(exc) else "Admin not created.", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(f"Admin {user.email} created for {' '.join(company.split())}. Sign in with that email and your password.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

"""Create a company and its first users.

    python -m tumi.seed --company "Lusaka Solar Co." --email admin@example.com --name "Your Name"
    python -m tumi.seed --demo            # Mock mode: two demo companies, one user per role

Passwords are printed once and stored only as salted hashes.
"""

from __future__ import annotations

import argparse
import os
import secrets

from sqlalchemy import select

from .auth import ROLES, hash_password, password_problem
from .config import load_settings
from .db import Company, Database, RuleSet, User

DEMO = [
    ("Lusaka Solar Co. (Demo)", "lusakasolar.test"),
    ("Copperbelt Sun Ltd (Demo)", "copperbeltsun.test"),
]


def create_company(db, name: str) -> Company:
    company = Company(name=name)
    db.add(company)
    db.flush()
    db.add(RuleSet(company_id=company.id))
    return company


def create_user(db, company: Company, email: str, name: str, role: str, password: str) -> User:
    user = User(company_id=company.id, email=email.lower(), name=name, role=role, password_hash=hash_password(password))
    db.add(user)
    return user


DEMO_ADMIN_EMAIL = "admin@lusakasolar.test"


def ensure_mock_demo_admin(db, settings) -> tuple[str, str] | None:
    """Mock mode only: make sure the demo Admin exists and give it a fresh password.

    Returns (email, password) to print in the terminal, or None in Live mode.
    The password changes on every start unless TUMI_DEMO_PASSWORD is set.
    """
    if not settings.is_mock:
        return None
    password = os.environ.get("TUMI_DEMO_PASSWORD") or secrets.token_urlsafe(9)
    if password_problem(password):
        password = secrets.token_urlsafe(9)
    user = db.scalar(select(User).where(User.email == DEMO_ADMIN_EMAIL))
    if user is None:
        name = DEMO[0][0]
        company = db.scalar(select(Company).where(Company.name == name)) or create_company(db, name)
        create_user(db, company, DEMO_ADMIN_EMAIL, "Demo Admin", "admin", password)
    else:
        user.password_hash = hash_password(password)
        user.active = True
    db.commit()
    return DEMO_ADMIN_EMAIL, password


RECEPTIONIST_DEMO_COMPANY = "Northside Plumbing & Heating (Demo)"
RECEPTIONIST_DEMO_EMAIL = "admin@northside.test"


def ensure_receptionist_demo(db, settings, password: str) -> str | None:
    """Mock mode only: a demo plumbing and heating company for receptionist mode.

    Shares the demo password printed at start-up. Returns the sign-in email, or None in Live mode.
    """
    if not settings.is_mock:
        return None
    user = db.scalar(select(User).where(User.email == RECEPTIONIST_DEMO_EMAIL))
    if user is None:
        company = (db.scalar(select(Company).where(Company.name == RECEPTIONIST_DEMO_COMPANY))
                   or create_company(db, RECEPTIONIST_DEMO_COMPANY))
        create_user(db, company, RECEPTIONIST_DEMO_EMAIL, "Demo Admin", "admin", password)
    else:
        user.password_hash = hash_password(password)
        user.active = True
    db.commit()
    return RECEPTIONIST_DEMO_EMAIL


def print_demo_admin(email: str, password: str, receptionist_email: str | None = None) -> None:
    line = "-" * 62
    extra = f"   Receptionist demo (plumbing and heating): {receptionist_email}, same password\n" if receptionist_email else ""
    print(
        f"\n{line}\n Tumi is in Mock mode. Demo sign-in (made-up data only):\n"
        f"   Email:    {email}\n   Password: {password}\n{extra}"
        f" A new password is set each start. Set TUMI_DEMO_PASSWORD to keep one.\n{line}\n",
        flush=True,
    )


def main() -> None:  # pragma: no cover - CLI
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--company")
    parser.add_argument("--email")
    parser.add_argument("--name", default="Admin")
    parser.add_argument("--password", help="Defaults to a random password, printed once")
    parser.add_argument("--demo", action="store_true", help="Create two demo companies with one user per role")
    args = parser.parse_args()

    settings = load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_url)
    database.create_all()
    db = database.SessionLocal()
    try:
        if args.demo:
            if not settings.is_mock:
                raise SystemExit("Demo companies are only created in Mock mode (TUMI_MODE=mock).")
            password = args.password or secrets.token_urlsafe(9)
            print("Demo sign-ins (Mock mode only). Password for all:", password)
            for company_name, domain in DEMO:
                if db.scalar(select(Company).where(Company.name == company_name)):
                    print(f"  {company_name} already exists; skipped.")
                    continue
                company = create_company(db, company_name)
                for role in ROLES:
                    email = f"{role}@{domain}"
                    create_user(db, company, email, f"Demo {role.capitalize()}", role, password)
                    print(f"  {company_name:28} {role:10} {email}")
            db.commit()
            return
        if not (args.company and args.email):
            parser.error("--company and --email are required (or use --demo)")
        if db.scalar(select(User).where(User.email == args.email.lower())):
            raise SystemExit("That email is already in use.")
        password = args.password or secrets.token_urlsafe(12)
        company = create_company(db, args.company)
        create_user(db, company, args.email, args.name, "admin", password)
        db.commit()
        print(f"Created {args.company} with admin {args.email}. Password: {password}")
    finally:
        db.close()


if __name__ == "__main__":  # pragma: no cover
    main()

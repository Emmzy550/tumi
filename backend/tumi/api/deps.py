"""Shared request dependencies: database, signed-in user, permissions, tenant scoping."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, TypeVar

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import LoginLimiter, can, roles_for, user_for_token
from ..calls import CallManager
from ..config import Settings
from ..db import Base, Company, Database, User
from ..hub import Hub

COOKIE = "tumi_session"
T = TypeVar("T", bound=Base)


@dataclass
class AppState:
    settings: Settings
    db: Database
    hub: Hub
    calls: CallManager
    limiter: LoginLimiter = field(default_factory=LoginLimiter)
    integration_cache: dict[str, Any] = field(default_factory=dict)


def state(request: Request) -> AppState:
    return request.app.state.tumi


def get_db(request: Request) -> Iterator[Session]:
    yield from state(request).db.session()


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = user_for_token(db, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


def require(permission: str) -> Callable[..., User]:
    def dep(user: User = Depends(current_user)) -> User:
        if not can(user.role, permission):
            raise HTTPException(status_code=403, detail={
                "message": "You don't have access to this action.",
                "roles": roles_for(permission),
            })
        return user
    return dep


def company_of(db: Session, user: User) -> Company:
    company = db.get(Company, user.company_id)
    if company is None:  # pragma: no cover - integrity guard
        raise HTTPException(status_code=404, detail="Company not found.")
    return company


def scoped_get(db: Session, model: type[T], obj_id: Any, user: User, label: str = "Record") -> T:
    """Fetch a tenant-owned record, or 404 if it belongs to another company.

    A record from another company is indistinguishable from a missing one.
    """
    obj = db.scalar(select(model).where(model.id == obj_id, model.company_id == user.company_id))  # type: ignore[attr-defined]
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return obj


def scoped(query: Any, model: type[Base], user: User) -> Any:
    return query.where(model.company_id == user.company_id)  # type: ignore[attr-defined]

"""FastAPI dependencies: JWT user + RBAC."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from jwt import PyJWTError

from app.config import get_settings
from app.db.connection import get_db
from app.db import users as users_db
from app.security.governance import check_rate_limit
from app.security.tokens import decode_token

ROLES = ("employee", "hr_specialist", "hr_manager", "admin")


def lang_from_header(accept_language: str | None) -> str:
    """"ar" when the client's preferred language is Arabic, else "en"."""
    first = (accept_language or "").split(",")[0].strip().lower()
    return "ar" if first.startswith("ar") else "en"


def get_request_lang(accept_language: str | None = Header(default=None)) -> str:
    """The UI sends its selected interface language as Accept-Language;
    endpoints use this to return Arabic text outside chat."""
    return lang_from_header(accept_language)


@dataclass
class CurrentUser:
    user_id: str
    employee_id: str
    username: str
    role: str


def roles_at_least(min_role: str) -> tuple[str, ...]:
    idx = ROLES.index(min_role)
    return ROLES[idx:]


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    return authorization.split(" ", 1)[1].strip()


def get_current_user(
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> CurrentUser:
    token = _bearer_token(authorization)
    try:
        payload = decode_token(token, expected_type="access")
    except PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc
    user = users_db.get_user_by_id(conn, payload["sub"])
    if user is None or not user.get("is_active"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive or unknown user",
        )
    return CurrentUser(
        user_id=user["user_id"],
        employee_id=user["employee_id"],
        username=user["username"],
        role=user["role"],
    )


def require_role(*roles: str):
    """403 unless JWT role is in the allowed set. Apply per-route."""

    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role",
            )
        return user

    return dependency


def limit_ai_requests(user: CurrentUser = Depends(get_current_user)) -> None:
    """429 when a user calls LLM-backed endpoints too often, so one account
    can't use up the shared provider quota in a burst."""
    if not check_rate_limit(f"ai:{user.user_id}", get_settings().ai_requests_per_minute):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait a minute and try again.",
            headers={"Retry-After": "60"},
        )


def owned_employee_id(user: CurrentUser, requested: str | None = None) -> str:
    """Employees may only act on their JWT employee_id. Higher roles may pass one."""
    if user.role == "employee":
        return user.employee_id
    return requested or user.employee_id

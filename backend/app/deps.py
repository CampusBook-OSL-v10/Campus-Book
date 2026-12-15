"""FastAPI dependencies: database session, core client, current user, core sync.

OWNER: Anas Rehman (F2024266098) - Sprint 2.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterator

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .core_client import CoreClient, CoreUnavailable
from .models import User
from .security import decode_token
from .services import restore_core

log = logging.getLogger("campusbook")
_bearer = HTTPBearer(auto_error=False)
_boot_lock = threading.Lock()


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_core(request: Request) -> CoreClient:
    return request.app.state.core


def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(401, "not authenticated", headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    try:
        claims = decode_token(creds.credentials, request.app.state.settings.jwt_secret)
        user = db.get(User, int(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized
    if user is None:
        raise unauthorized
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin only")
    return user


def ensure_core_synced(app, db: Session) -> None:
    """If the core restarted (new boot id) refill its memory from MySQL first."""
    core: CoreClient = app.state.core
    try:
        boot = core.info()["boot"]
        if boot != app.state.core_boot:
            with _boot_lock:
                if boot != app.state.core_boot:  # nobody else did it meanwhile
                    restore_core(db, core)
                    app.state.core_boot = boot
    except CoreUnavailable as exc:
        raise HTTPException(503, f"booking core unavailable: {exc}")


def core_ready(request: Request, db: Session = Depends(get_db)) -> None:
    ensure_core_synced(request.app, db)

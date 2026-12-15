"""Account endpoints: register, login, me.

OWNER: Anas Rehman (F2024266098) - Sprint 2.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_user, get_db
from ..models import User
from ..security import hash_password, make_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=schemas.UserOut, status_code=201)
def register(body: schemas.RegisterIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "email already registered")
    iters = request.app.state.settings.pbkdf2_iterations
    user = User(name=body.name, email=email, password_hash=hash_password(body.password, iters), role=body.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two registrations at the same moment
        db.rollback()
        raise HTTPException(409, "email already registered")
    return user


@router.post("/login", response_model=schemas.TokenOut)
def login(body: schemas.LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    # Same error for "no such user" and "wrong password" so emails cannot be probed.
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "wrong email or password")
    s = request.app.state.settings
    return schemas.TokenOut(access_token=make_token(user.id, user.role, s.jwt_secret, s.jwt_expire_minutes),
                            role=user.role)


@router.get("/me", response_model=schemas.UserOut)
def me(user: User = Depends(current_user)):
    return user

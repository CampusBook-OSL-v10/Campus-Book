"""Admin statistics and the /health check.

OWNER: Abdullah Afzal (F2024266059) - Sprint 2.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core_client import CoreClient, CoreUnavailable
from ..deps import core_ready, get_core, get_db, require_admin
from ..models import Booking, Resource, User, WaitTicket

admin = APIRouter(prefix="/admin", tags=["admin"])
misc = APIRouter(tags=["health"])


@admin.get("/stats")
def stats(_: User = Depends(require_admin), db: Session = Depends(get_db), core: CoreClient = Depends(get_core),
          _ready: None = Depends(core_ready)):
    return {
        "core": core.stats(),
        "database": {
            "users": db.query(User).count(),
            "resources": db.query(Resource).filter(Resource.active.is_(True)).count(),
            "active_bookings": db.query(Booking).filter(Booking.status == "active").count(),
            "waiting_tickets": db.query(WaitTicket).filter(WaitTicket.status == "waiting").count(),
        },
    }


@misc.get("/health")
def health(request: Request, db: Session = Depends(get_db)):
    try:
        core_ok = request.app.state.core.ping()
    except CoreUnavailable:
        core_ok = False
    try:
        db.execute(select(1))
        db_ok = True
    except Exception:
        db_ok = False
    return {"api": "ok", "core": "ok" if core_ok else "down", "db": "ok" if db_ok else "down"}

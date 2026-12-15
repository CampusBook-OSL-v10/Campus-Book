"""CampusBook API. Run with: uvicorn app.main:app --host 0.0.0.0 --port 8000

OWNER: Amna Durrani (F2024266095) - Sprint 2 (wiring, startup, CORS).
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from . import errors
from .routers import admin, auth, bookings, resources
from .config import Settings
from .core_client import CoreClient, CoreError, CoreUnavailable
from .db import Base, make_engine, make_session_factory
from .deps import ensure_core_synced
from .models import Resource, User
from .security import hash_password
from .services import BookingError

log = logging.getLogger("campusbook")


def seed(app: FastAPI) -> None:
    s: Settings = app.state.settings
    with app.state.SessionLocal() as db:
        if s.admin_password and not db.scalar(select(User).where(User.email == s.admin_email.lower())):
            db.add(User(name="Administrator", email=s.admin_email.lower(), role="admin",
                        password_hash=hash_password(s.admin_password, s.pbkdf2_iterations)))
        for item in filter(None, (x.strip() for x in s.seed_resources.split(","))):
            code, _, rest = item.partition(":")
            name, _, kind = rest.partition(":")
            if not db.scalar(select(Resource).where(Resource.code == code)):
                db.add(Resource(code=code, name=name or code, kind=kind or "other", active=True))
        db.commit()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(app.state.engine)
        seed(app)
        # Wait for the core, then fill its memory from MySQL. If it never shows up we
        # still start; the first booking request retries (ensure_core_synced).
        deadline = time.time() + settings.core_wait_seconds
        while True:
            try:
                with app.state.SessionLocal() as db:
                    ensure_core_synced(app, db)
                break
            except Exception as exc:  # HTTPException(503) when the core is down
                if time.time() >= deadline:
                    log.warning("core not reachable at startup (%s); will retry on first request", exc)
                    break
                time.sleep(0.5)
        yield
        app.state.engine.dispose()

    app = FastAPI(title="CampusBook API", version="0.2.0", lifespan=lifespan,
                  description="Bundle bookings for department labs and equipment. "
                              "Decisions are made by the C++ core (campusbookd); this API adds users, "
                              "JWT auth and the MySQL record.")
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.SessionLocal = make_session_factory(app.state.engine)
    app.state.core = CoreClient(settings.core_socket, settings.core_tcp, settings.core_timeout,
                                settings.core_max_connections)
    app.state.core_boot = None

    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"],
                       allow_headers=["*"], allow_credentials=False)
    for r in (auth.router, resources.router, bookings.bookings, bookings.waitlist, admin.admin, admin.misc):
        app.include_router(r)
    app.add_exception_handler(BookingError, errors.handle_booking_error)
    app.add_exception_handler(CoreUnavailable, errors.handle_core_unavailable)
    app.add_exception_handler(CoreError, errors.handle_core_error)
    return app


app = create_app()

"""Turn service/core exceptions into HTTP answers.

OWNER: Anas Rehman (F2024266098) - Sprint 2.
"""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from .core_client import CoreError, CoreUnavailable
from .services import BookingError


def handle_booking_error(_request: Request, exc: BookingError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


def handle_core_unavailable(_request: Request, exc: CoreUnavailable):
    return JSONResponse(status_code=503, content={"detail": f"booking core unavailable: {exc}"})


def handle_core_error(_request: Request, exc: CoreError):
    return JSONResponse(status_code=502, content={"detail": f"unexpected reply from booking core: {exc.reply}"})

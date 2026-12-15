"""Booking and waitlist endpoints (bundle bookings are the core of the product).

OWNER: Anas Rehman (F2024266098) - Sprint 2.
"""
from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..core_client import CoreClient
from ..deps import core_ready, current_user, get_core, get_db
from ..models import Booking, User, WaitTicket
from ..services import book_bundle, cancel_booking, leave_waitlist, sync_waitlist

bookings = APIRouter(prefix="/bookings", tags=["bookings"])
waitlist = APIRouter(prefix="/waitlist", tags=["waitlist"])


def _booking_out(b: Booking) -> schemas.BookingOut:
    return schemas.BookingOut(id=b.id, user_id=b.user_id, resources=sorted(i.resource_code for i in b.items),
                              date=b.date, hour=b.hour, status=b.status, created_at=b.created_at)


def _ticket_out(t: WaitTicket) -> schemas.TicketOut:
    return schemas.TicketOut(id=t.id, resources=t.resources.split(","), date=t.date, hour=t.hour,
                             status=t.status, booking_id=t.booking_id)


@bookings.post("", response_model=schemas.BookResult, status_code=201)
def create_booking(body: schemas.BookingIn, request: Request, user: User = Depends(current_user),
                   db: Session = Depends(get_db), core: CoreClient = Depends(get_core),
                   _ready: None = Depends(core_ready)):
    """Bundle booking. 201 = confirmed, 202 = waitlisted, 409 = taken and waitlist full."""
    if body.date < Date.today():
        raise HTTPException(422, "date is in the past")
    result = book_bundle(db, core, user, body.resources, body.date, body.hour)
    if result["status"] == "confirmed":
        return schemas.BookResult(status="confirmed", booking=_booking_out(result["booking"]))
    out = schemas.BookResult(status="waitlisted", ticket=_ticket_out(result["ticket"]))
    return JSONResponse(status_code=202, content=out.model_dump(mode="json"))


@bookings.get("", response_model=list[schemas.BookingOut])
def my_bookings(all: bool = Query(False, description="admin only: everyone's bookings"),
                status: str = Query("active", pattern="^(active|cancelled|all)$"),
                user: User = Depends(current_user), db: Session = Depends(get_db),
                core: CoreClient = Depends(get_core), _ready: None = Depends(core_ready)):
    if all and user.role != "admin":
        raise HTTPException(403, "admin only")
    sync_waitlist(db, core)
    q = select(Booking).order_by(Booking.date, Booking.hour, Booking.id)
    if not all:
        q = q.where(Booking.user_id == user.id)
    if status != "all":
        q = q.where(Booking.status == status)
    return [_booking_out(b) for b in db.scalars(q)]


@bookings.get("/{booking_id}", response_model=schemas.BookingOut)
def get_booking(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = db.get(Booking, booking_id)
    if b is None or (user.role != "admin" and b.user_id != user.id):
        raise HTTPException(404, "booking not found")
    return _booking_out(b)


@bookings.delete("/{booking_id}", response_model=schemas.BookingOut)
def delete_booking(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                   core: CoreClient = Depends(get_core), _ready: None = Depends(core_ready)):
    return _booking_out(cancel_booking(db, core, user, booking_id))


@waitlist.get("", response_model=list[schemas.TicketOut])
def my_tickets(user: User = Depends(current_user), db: Session = Depends(get_db),
               core: CoreClient = Depends(get_core), _ready: None = Depends(core_ready)):
    sync_waitlist(db, core)
    q = select(WaitTicket).where(WaitTicket.user_id == user.id).order_by(WaitTicket.id)
    return [_ticket_out(t) for t in db.scalars(q)]


@waitlist.get("/{ticket_id}", response_model=schemas.TicketOut)
def get_ticket(ticket_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
               core: CoreClient = Depends(get_core), _ready: None = Depends(core_ready)):
    sync_waitlist(db, core)
    t = db.get(WaitTicket, ticket_id)
    if t is None or (user.role != "admin" and t.user_id != user.id):
        raise HTTPException(404, "ticket not found")
    return _ticket_out(t)


@waitlist.delete("/{ticket_id}", response_model=schemas.TicketOut)
def leave(ticket_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
          core: CoreClient = Depends(get_core), _ready: None = Depends(core_ready)):
    return _ticket_out(leave_waitlist(db, core, user, ticket_id))

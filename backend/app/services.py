"""Booking logic: glue between the C++ core (decides) and MySQL (remembers).

OWNER: Anas Rehman (F2024266098) - Sprint 2 (bookings, waitlist, restore_core).

Rule of thumb: the CORE decides who gets a slot; the DATABASE records the result and
its unique constraint is the last line of defence if the two ever disagree.
"""
from __future__ import annotations

import logging
import threading
from datetime import date as Date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .core_client import CoreClient
from .models import Booking, BookingItem, Resource, User, WaitTicket, utcnow

log = logging.getLogger("campusbook")

# Several API requests can poll the waitlist at once; serialise it inside this process
# so one promotion is never recorded twice.
_sync_lock = threading.RLock()
_restore_lock = threading.Lock()


class BookingError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


# ----------------------------------------------------------------- helpers --

def _create_booking(db: Session, user_id: int, core_id: int, codes: list[str], day: Date, hour: int) -> Booking:
    """Insert a booking and its items. Raises IntegrityError on a double booking."""
    b = Booking(core_id=core_id, user_id=user_id, date=day, hour=hour, status="active")
    b.items = [BookingItem(resource_code=c, date=day, hour=hour, active=1) for c in codes]
    db.add(b)
    db.flush()  # the unique constraint is checked here
    return b


def _active_booking_by_core_id(db: Session, core_id: int) -> Booking | None:
    return db.scalar(select(Booking).where(Booking.core_id == core_id, Booking.status == "active"))


# -------------------------------------------------------------------- book --

def book_bundle(db: Session, core: CoreClient, user: User, codes: list[str], day: Date, hour: int) -> dict:
    """Book a lab + projector + laptops together: all of it, or none of it."""
    if len(set(codes)) != len(codes):
        raise BookingError(422, "a resource is listed twice")
    codes = sorted(codes)  # the core sorts too; same order everywhere
    known = set(db.scalars(select(Resource.code).where(Resource.code.in_(codes), Resource.active.is_(True))))
    missing = [c for c in codes if c not in known]
    if missing:
        raise BookingError(404, f"unknown resource: {', '.join(missing)}")

    kind, number = core.book(user.id, codes, day.isoformat(), hour)

    if kind == "granted":
        try:
            booking = _create_booking(db, user.id, number, codes, day, hour)
            db.commit()
        except IntegrityError:
            # Core said yes but the database already has a live booking for a slot:
            # they disagree. The database wins; give the core's booking back.
            db.rollback()
            log.error("core/db disagreement on %s %s %s", codes, day, hour)
            core.cancel(0, number)
            raise BookingError(409, "that slot is already booked")
        return {"status": "confirmed", "booking": booking}

    if kind == "waitlisted":
        ticket = WaitTicket(core_ticket=number, user_id=user.id, resources=",".join(codes),
                            date=day, hour=hour, status="waiting")
        db.add(ticket)
        db.commit()
        return {"status": "waitlisted", "ticket": ticket}

    raise BookingError(409, "slot is taken and its waitlist is full")


# ------------------------------------------------------------------ cancel --

def cancel_booking(db: Session, core: CoreClient, user: User, booking_id: int) -> Booking:
    b = db.get(Booking, booking_id)
    if b is None or b.status != "active":
        raise BookingError(404, "booking not found")
    if user.role != "admin" and b.user_id != user.id:
        raise BookingError(403, "this is not your booking")

    core.cancel(0 if user.role == "admin" else user.id, b.core_id)  # "notfound" is fine: core forgot it
    b.status = "cancelled"
    b.cancelled_at = utcnow()
    for item in b.items:
        item.active = None  # frees the slot in the unique index
    db.commit()
    sync_waitlist(db, core)  # the core may just have promoted someone
    return b


# ---------------------------------------------------------------- waitlist --

def sync_waitlist(db: Session, core: CoreClient) -> int:
    """Ask the core about every waiting ticket and record what changed.

    The core promotes a waiter by itself when a booking is cancelled, but it cannot
    call us, so we look whenever someone views bookings or the calendar.
    Returns the number of tickets that changed.
    """
    changed = 0
    with _sync_lock:
        tickets = db.scalars(
            select(WaitTicket).where(WaitTicket.status == "waiting").order_by(WaitTicket.id).with_for_update()
        ).all()
        for t in tickets:
            state, number = core.status(t.core_ticket)
            if state == "waiting":
                continue
            if state == "granted":
                codes = t.resources.split(",")
                try:
                    with db.begin_nested():
                        b = _create_booking(db, t.user_id, number, codes, t.date, t.hour)
                    t.status, t.booking_id = "granted", b.id
                except IntegrityError:
                    mine = _active_booking_by_core_id(db, number)
                    if mine is not None:  # already recorded by an earlier poll
                        t.status, t.booking_id = "granted", mine.id
                    else:  # genuine disagreement: database wins
                        log.error("promotion %s conflicts with the database", number)
                        core.cancel(0, number)
                        t.status = "expired"
            elif state == "left":
                t.status = "left"
            else:  # core does not know the ticket (it restarted)
                t.status = "expired"
            changed += 1
        db.commit()
    return changed


def leave_waitlist(db: Session, core: CoreClient, user: User, ticket_id: int) -> WaitTicket:
    t = db.get(WaitTicket, ticket_id)
    if t is None:
        raise BookingError(404, "ticket not found")
    if user.role != "admin" and t.user_id != user.id:
        raise BookingError(403, "this is not your ticket")
    sync_waitlist(db, core)
    db.refresh(t)
    if t.status != "waiting":
        raise BookingError(409, f"ticket is already {t.status}")
    core.leave(0 if user.role == "admin" else user.id, t.core_ticket)
    t.status = "left"
    db.commit()
    return t


# ----------------------------------------------------------------- restore --

def restore_core(db: Session, core: CoreClient) -> dict:
    """Make the core's memory match MySQL. Safe to run any number of times.

    1. Register every active resource (ADDRES; already-known is fine).
    2. RESTORE every active booking under its original id.
    3. Only if the core came up completely empty: put the waiting tickets back in
       the order they were created (BOOK again), so nobody loses their place.
    """
    with _restore_lock:
        stats = core.stats()
        fresh = stats.get("granted") == 0 and stats.get("active") == 0 and stats.get("waiting") == 0
        report = {"fresh": fresh, "restored": 0, "conflicts": 0, "requeued": 0, "expired": 0}

        for code in db.scalars(select(Resource.code).where(Resource.active.is_(True))):
            core.addres(code)

        for b in db.scalars(select(Booking).where(Booking.status == "active").order_by(Booking.id)):
            codes = sorted(i.resource_code for i in b.items)
            result = core.restore(b.core_id, b.user_id, codes, b.date.isoformat(), b.hour)
            if result == "conflict":
                report["conflicts"] += 1
                log.error("restore conflict for booking %s", b.id)
            elif result == "ok":
                report["restored"] += 1

        if fresh:
            for t in db.scalars(select(WaitTicket).where(WaitTicket.status == "waiting").order_by(WaitTicket.id)):
                kind, number = core.book(t.user_id, t.resources.split(","), t.date.isoformat(), t.hour)
                if kind == "waitlisted":
                    t.core_ticket = number
                    report["requeued"] += 1
                elif kind == "granted":  # the slot was free after all
                    b = _create_booking(db, t.user_id, number, t.resources.split(","), t.date, t.hour)
                    t.status, t.booking_id = "granted", b.id
                else:
                    t.status = "expired"
                    report["expired"] += 1
            db.commit()
        log.info("core restore: %s", report)
        return report

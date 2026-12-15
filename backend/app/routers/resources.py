"""Resource list, add (admin) and the live per-resource calendar.

OWNER: Abdullah Afzal (F2024266059) - Sprint 2.
"""
from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..core_client import CoreClient, CoreUnavailable
from ..deps import core_ready, current_user, get_core, get_db, require_admin
from ..models import Booking, BookingItem, Resource, User
from ..services import sync_waitlist

router = APIRouter(prefix="/resources", tags=["resources"])


@router.get("", response_model=list[schemas.ResourceOut])
def list_resources(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Resource).where(Resource.active.is_(True)).order_by(Resource.code)).all()


@router.post("", response_model=schemas.ResourceOut, status_code=201)
def add_resource(body: schemas.ResourceIn, _: User = Depends(require_admin), db: Session = Depends(get_db),
                 core: CoreClient = Depends(get_core)):
    if db.scalar(select(Resource).where(Resource.code == body.code)):
        raise HTTPException(409, "resource code already exists")
    r = Resource(code=body.code, name=body.name, kind=body.kind, active=True)
    db.add(r)
    db.commit()
    try:
        core.addres(r.code)
    except CoreUnavailable:
        pass  # restore_core registers it the next time the core is reached
    return r


@router.get("/{code}/calendar", response_model=schemas.CalendarOut)
def calendar(code: str, date: Date, user: User = Depends(current_user), db: Session = Depends(get_db),
             core: CoreClient = Depends(get_core), _ready: None = Depends(core_ready)):
    """One live calendar per resource: 08:00-18:00 in one-hour slots."""
    if db.scalar(select(Resource).where(Resource.code == code, Resource.active.is_(True))) is None:
        raise HTTPException(404, "unknown resource")
    sync_waitlist(db, core)  # show promotions that happened since the last look
    rows = db.execute(
        select(BookingItem.hour, Booking.id, Booking.user_id)
        .join(Booking, Booking.id == BookingItem.booking_id)
        .where(BookingItem.resource_code == code, BookingItem.date == date, BookingItem.active == 1)
    ).all()
    taken = {h: (bid, uid) for h, bid, uid in rows}
    slots = []
    for h in range(8, 18):
        if h in taken:
            bid, uid = taken[h]
            slots.append(schemas.SlotOut(hour=h, time=f"{h:02d}:00-{h + 1:02d}:00", status="booked",
                                         booking_id=bid if (user.role == "admin" or uid == user.id) else None,
                                         mine=uid == user.id))
        else:
            slots.append(schemas.SlotOut(hour=h, time=f"{h:02d}:00-{h + 1:02d}:00", status="free"))
    return schemas.CalendarOut(resource=code, date=date, slots=slots)

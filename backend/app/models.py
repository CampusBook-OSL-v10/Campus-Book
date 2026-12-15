"""Database tables.

OWNER: Talha Ahmad (F2024266518) - Sprint 2 (SQL layer).

The important line is UniqueConstraint("resource_code", "date", "hour", "active") on
BookingItem. `active` is 1 while the booking is live and NULL once it is cancelled.
SQL treats NULLs as distinct inside a unique index, so cancelled rows never block a
slot but two LIVE rows for the same resource and slot can never exist. This is the
proposal's safety net: even if the C++ core and the database ever disagree, the
database refuses the double booking.
"""
from __future__ import annotations

from datetime import date as Date, datetime, timezone

from sqlalchemy import Boolean, Date as SADate, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(190), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="student")  # student | staff | admin
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Resource(Base):
    __tablename__ = "resources"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # same id the core uses
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20), default="other")  # lab | projector | laptop | other
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[int] = mapped_column(primary_key=True)
    core_id: Mapped[int] = mapped_column(Integer, index=True)  # booking id inside the C++ core
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[Date] = mapped_column(SADate)
    hour: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    items: Mapped[list["BookingItem"]] = relationship(back_populates="booking", cascade="all, delete-orphan")


class BookingItem(Base):
    """One resource of a bundle for one slot."""

    __tablename__ = "booking_items"
    __table_args__ = (UniqueConstraint("resource_code", "date", "hour", "active", name="uq_slot_active"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"), index=True)
    resource_code: Mapped[str] = mapped_column(String(32))
    date: Mapped[Date] = mapped_column(SADate)
    hour: Mapped[int] = mapped_column(Integer)
    active: Mapped[int | None] = mapped_column(Integer, nullable=True, default=1)
    booking: Mapped[Booking] = relationship(back_populates="items")


class WaitTicket(Base):
    """A request that the core put on a waitlist. The core only keeps it in memory."""

    __tablename__ = "wait_tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    core_ticket: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    resources: Mapped[str] = mapped_column(String(300))  # "LAB1,PROJ1"
    date: Mapped[Date] = mapped_column(SADate)
    hour: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="waiting")  # waiting | granted | left | expired
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# Explicit engine and charset (names may contain non-English letters). Also what schema.sql shows.
for _table in Base.metadata.tables.values():
    _table.kwargs.update(mysql_engine="InnoDB", mysql_charset="utf8mb4")

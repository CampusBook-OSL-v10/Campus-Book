"""Request and response shapes (Pydantic).

OWNER: Abdullah Afzal (F2024266059) - Sprint 2.
"""
from __future__ import annotations

from datetime import date as Date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CODE_PATTERN = r"^[A-Za-z0-9_-]{1,32}$"  # identical to the core's valid_resource_id
# Plain format check on purpose: strict validators reject dev domains such as
# admin@campusbook.local, and the real proof of an address is not our job here.
Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=190, strip_whitespace=True)]


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: Email
    password: str = Field(min_length=8, max_length=128)
    role: Literal["student", "staff"] = "student"  # admins are created by the server operator only


class LoginIn(BaseModel):
    email: Email
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str


class ResourceIn(BaseModel):
    code: str = Field(pattern=CODE_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["lab", "projector", "laptop", "other"] = "other"


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name: str
    kind: str
    active: bool


class BookingIn(BaseModel):
    resources: list[str] = Field(min_length=1, max_length=8)
    date: Date
    hour: int = Field(ge=8, le=17, description="slot start hour, 8 = 08:00-09:00 ... 17 = 17:00-18:00")


class BookingOut(BaseModel):
    id: int
    user_id: int
    resources: list[str]
    date: Date
    hour: int
    status: str
    created_at: datetime


class TicketOut(BaseModel):
    id: int
    resources: list[str]
    date: Date
    hour: int
    status: str
    booking_id: int | None


class BookResult(BaseModel):
    status: Literal["confirmed", "waitlisted"]
    booking: BookingOut | None = None
    ticket: TicketOut | None = None


class SlotOut(BaseModel):
    hour: int
    time: str
    status: Literal["free", "booked"]
    booking_id: int | None = None
    mine: bool = False


class CalendarOut(BaseModel):
    resource: str
    date: Date
    slots: list[SlotOut]

"""OWNER: Talha Ahmad (F2024266518) - Sprint 2. The SQL layer."""
import datetime as dt
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Booking, BookingItem
from conftest import book


def test_schema_sql_matches_the_models():
    """sql/schema.sql is generated; if someone edits a model they must regenerate it."""
    script = Path(__file__).resolve().parents[1] / "scripts" / "dump_schema.py"
    r = subprocess.run([sys.executable, str(script), "--check"])
    assert r.returncode == 0, "run: python scripts/dump_schema.py"


def test_database_unique_constraint_blocks_double_booking(client, make_user, day):
    """The proposal's safety net: even if the core were bypassed, MySQL/SQLite refuses."""

    ali = make_user("ali")
    assert book(client, ali, ["LAB1"], day, 10).status_code == 201
    d = dt.date.fromisoformat(day)
    with client.app.state.SessionLocal() as db:
        b = Booking(core_id=999, user_id=1, date=d, hour=10, status="active")
        b.items = [BookingItem(resource_code="LAB1", date=d, hour=10, active=1)]
        db.add(b)
        with pytest.raises(IntegrityError):
            db.commit()


def test_cancelled_rows_do_not_block_the_slot(client, make_user, day):
    """`active` is NULL after a cancel, so the same slot can be booked again."""
    ali = make_user("ali")
    first = book(client, ali, ["LAB1"], day, 10).json()["booking"]
    client.delete(f"/bookings/{first['id']}", headers=ali)
    assert book(client, ali, ["LAB1"], day, 10).status_code == 201
    d = dt.date.fromisoformat(day)
    with client.app.state.SessionLocal() as db:
        rows = db.query(BookingItem).filter_by(resource_code="LAB1", date=d, hour=10).all()
        assert sorted(r.active is None for r in rows) == [False, True]  # one cancelled, one live

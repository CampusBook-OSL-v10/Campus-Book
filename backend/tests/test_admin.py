"""OWNER: Abdullah Afzal (F2024266059) - Sprint 2. Admin statistics and /health."""
from conftest import book


def test_admin_stats(client, make_user, admin, day):
    ali = make_user("ali")
    book(client, ali, ["LAB1"], day, 10)
    s = client.get("/admin/stats", headers=admin).json()
    assert s["core"]["active"] == 1 and s["database"]["active_bookings"] == 1 and s["core"]["double_bookings"] == 0
    assert client.get("/admin/stats", headers=ali).status_code == 403


def test_health(client):
    assert client.get("/health").json() == {"api": "ok", "core": "ok", "db": "ok"}

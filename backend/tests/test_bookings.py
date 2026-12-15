"""OWNER: Anas Rehman (F2024266098) - Sprint 2. Bundles, waitlist, cancel, permissions."""
from datetime import date, timedelta

from conftest import book


def test_bundle_is_confirmed_all_at_once(client, make_user, day):
    ali = make_user("ali")
    r = book(client, ali, ["LAB1", "PROJ1", "LAP1"], day, 10)
    assert r.status_code == 201
    b = r.json()["booking"]
    assert r.json()["status"] == "confirmed" and b["resources"] == ["LAB1", "LAP1", "PROJ1"]
    for code in ("LAB1", "PROJ1", "LAP1"):
        slot = client.get(f"/resources/{code}/calendar?date={day}", headers=ali).json()["slots"][2]
        assert slot["status"] == "booked"


def test_bundle_is_all_or_nothing(client, make_user, day):
    ali, bob = make_user("ali"), make_user("bob")
    assert book(client, ali, ["PROJ1"], day, 10).status_code == 201
    r = book(client, bob, ["LAB1", "PROJ1"], day, 10)  # projector is taken
    assert r.status_code == 202 and r.json()["status"] == "waitlisted"
    # Bob holds NOTHING: the free lab must still be bookable by someone else.
    cal = client.get(f"/resources/LAB1/calendar?date={day}", headers=bob).json()["slots"][2]
    assert cal["status"] == "free"
    assert book(client, make_user("cy"), ["LAB1"], day, 10).status_code == 201


def test_same_resource_twice_in_a_bundle_rejected(client, make_user, day):
    assert book(client, make_user("ali"), ["LAB1", "LAB1"], day, 10).status_code == 422


def test_validation(client, make_user, day):
    ali = make_user("ali")
    assert book(client, ali, ["LAB1"], day, 7).status_code == 422          # before 08:00
    assert book(client, ali, ["LAB1"], day, 18).status_code == 422         # after 18:00
    assert book(client, ali, [], day, 10).status_code == 422               # empty bundle
    assert book(client, ali, ["LAB1"], "not-a-date", 10).status_code == 422
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert book(client, ali, ["LAB1"], yesterday, 10).status_code == 422   # in the past
    assert book(client, ali, ["NOPE"], day, 10).status_code == 404
    assert client.post("/bookings", json={"resources": ["LAB1"], "date": day, "hour": 9}).status_code == 401


def test_waitlist_promotion_after_cancel(client, make_user, day):
    ali, bob = make_user("ali"), make_user("bob")
    first = book(client, ali, ["LAB1"], day, 10).json()["booking"]
    w = book(client, bob, ["LAB1"], day, 10)
    ticket = w.json()["ticket"]
    assert w.status_code == 202 and ticket["status"] == "waiting"

    assert client.delete(f"/bookings/{first['id']}", headers=ali).status_code == 200

    t = client.get(f"/waitlist/{ticket['id']}", headers=bob).json()
    assert t["status"] == "granted" and t["booking_id"] is not None
    mine = client.get("/bookings", headers=bob).json()
    assert [b["id"] for b in mine] == [t["booking_id"]]
    assert client.get("/bookings", headers=ali).json() == []  # Ali's is cancelled


def test_waitlist_is_first_come_first_served(client, make_user, day):
    ali, bob, cy = make_user("ali"), make_user("bob"), make_user("cy")
    first = book(client, ali, ["LAB1"], day, 10).json()["booking"]
    t_bob = book(client, bob, ["LAB1"], day, 10).json()["ticket"]
    t_cy = book(client, cy, ["LAB1"], day, 10).json()["ticket"]
    client.delete(f"/bookings/{first['id']}", headers=ali)
    assert client.get(f"/waitlist/{t_bob['id']}", headers=bob).json()["status"] == "granted"
    assert client.get(f"/waitlist/{t_cy['id']}", headers=cy).json()["status"] == "waiting"


def test_waitlist_full_returns_409(client, make_user, day):
    first = make_user("owner")
    assert book(client, first, ["LAB1"], day, 10).status_code == 201
    for i in range(3):  # core runs with --max-waitlist 3 in the tests
        assert book(client, make_user(f"w{i}"), ["LAB1"], day, 10).status_code == 202
    assert book(client, make_user("late"), ["LAB1"], day, 10).status_code == 409


def test_leave_waitlist(client, make_user, day):
    ali, bob = make_user("ali"), make_user("bob")
    first = book(client, ali, ["LAB1"], day, 10).json()["booking"]
    t = book(client, bob, ["LAB1"], day, 10).json()["ticket"]
    r = client.delete(f"/waitlist/{t['id']}", headers=bob)
    assert r.status_code == 200 and r.json()["status"] == "left"
    client.delete(f"/bookings/{first['id']}", headers=ali)
    assert client.get("/bookings", headers=bob).json() == []  # a user who left is never promoted


def test_only_owner_or_admin_may_cancel(client, make_user, admin, day):
    ali, bob = make_user("ali"), make_user("bob")
    b1 = book(client, ali, ["LAB1"], day, 10).json()["booking"]
    b2 = book(client, ali, ["LAB2"], day, 10).json()["booking"]
    assert client.delete(f"/bookings/{b1['id']}", headers=bob).status_code == 403
    assert client.delete(f"/bookings/{b1['id']}", headers=ali).status_code == 200
    assert client.delete(f"/bookings/{b1['id']}", headers=ali).status_code == 404  # already cancelled
    assert client.delete(f"/bookings/{b2['id']}", headers=admin).status_code == 200


def test_bookings_listing_privacy(client, make_user, admin, day):
    ali, bob = make_user("ali"), make_user("bob")
    book(client, ali, ["LAB1"], day, 10)
    book(client, bob, ["LAB2"], day, 11)
    assert len(client.get("/bookings", headers=ali).json()) == 1
    assert client.get("/bookings?all=true", headers=ali).status_code == 403
    assert len(client.get("/bookings?all=true", headers=admin).json()) == 2
    b_id = client.get("/bookings", headers=bob).json()[0]["id"]
    assert client.get(f"/bookings/{b_id}", headers=ali).status_code == 404  # not even visible


def test_cancel_frees_slot_in_database_and_core(client, make_user, day):
    ali = make_user("ali")
    b = book(client, ali, ["LAB1", "PROJ1"], day, 10).json()["booking"]
    client.delete(f"/bookings/{b['id']}", headers=ali)
    again = book(client, ali, ["LAB1", "PROJ1"], day, 10)
    assert again.status_code == 201  # rebooking the same slot works

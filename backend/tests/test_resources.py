"""OWNER: Abdullah Afzal (F2024266059) - Sprint 2."""
from conftest import book


def test_seeded_resources_are_listed(client, make_user):
    h = make_user("ali")
    codes = [r["code"] for r in client.get("/resources", headers=h).json()]
    assert {"LAB1", "PROJ1", "LAP1"} <= set(codes)


def test_only_admin_adds_resources_and_core_learns_them(client, make_user, admin, day):
    ali = make_user("ali")
    body = {"code": "LAB9", "name": "Lab 9", "kind": "lab"}
    assert client.post("/resources", headers=ali, json=body).status_code == 403
    assert client.post("/resources", headers=admin, json=body).status_code == 201
    assert client.post("/resources", headers=admin, json=body).status_code == 409
    assert book(client, ali, ["LAB9"], day, 9).status_code == 201  # the core accepts it


def test_bad_resource_code_rejected(client, admin):
    r = client.post("/resources", headers=admin, json={"code": "bad code!", "name": "x"})
    assert r.status_code == 422


def test_calendar_shows_free_and_booked_slots(client, make_user, day):
    ali, bob = make_user("ali"), make_user("bob")
    assert book(client, ali, ["LAB1"], day, 10).status_code == 201
    cal = client.get(f"/resources/LAB1/calendar?date={day}", headers=bob).json()
    assert [s["hour"] for s in cal["slots"]] == list(range(8, 18))
    ten = cal["slots"][2]
    assert ten["status"] == "booked" and ten["mine"] is False and ten["booking_id"] is None  # not leaked
    assert cal["slots"][3]["status"] == "free"
    mine = client.get(f"/resources/LAB1/calendar?date={day}", headers=ali).json()["slots"][2]
    assert mine["mine"] is True and mine["booking_id"] is not None


def test_calendar_unknown_resource_404(client, make_user, day):
    assert client.get(f"/resources/NOPE/calendar?date={day}", headers=make_user("ali")).status_code == 404

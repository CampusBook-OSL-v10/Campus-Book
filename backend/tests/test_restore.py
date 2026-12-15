"""OWNER: Talha Ahmad (F2024266518) - Sprint 2.
The proposal's first risk: the core crashes and forgets everything. MySQL must refill it."""
from conftest import book


def test_core_crash_loses_nothing(client, core, make_user, admin, day):
    ali, bob, cy = make_user("ali"), make_user("bob"), make_user("cy")
    b1 = book(client, ali, ["LAB1", "PROJ1"], day, 10).json()["booking"]
    t_bob = book(client, bob, ["LAB1"], day, 10).json()["ticket"]     # waiting behind Ali

    core.restart()  # kill -9 and start an EMPTY core

    # Ali's slot is still taken: Cy cannot take it, and joins the queue behind Bob.
    r = book(client, cy, ["PROJ1"], day, 10)
    assert r.status_code == 202
    t_cy = r.json()["ticket"]

    stats = client.get("/admin/stats", headers=admin).json()
    assert stats["core"]["active"] == 1 and stats["core"]["waiting"] == 2   # restored + re-queued

    # Cancelling Ali's booking still promotes Bob first, as before the crash.
    assert client.delete(f"/bookings/{b1['id']}", headers=ali).status_code == 200
    assert client.get(f"/waitlist/{t_bob['id']}", headers=bob).json()["status"] == "granted"
    assert client.get(f"/waitlist/{t_cy['id']}", headers=cy).json()["status"] == "granted"


def test_new_bookings_never_reuse_a_restored_id(client, core, make_user, day):
    ali = make_user("ali")
    ids = [book(client, ali, ["LAB1"], day, h).json()["booking"]["id"] for h in (9, 10, 11)]
    core.restart()
    new = book(client, ali, ["LAB2"], day, 9).json()["booking"]
    assert new["id"] not in ids
    # the restored booking is cancellable (the core knows it under its original id)
    assert client.delete(f"/bookings/{ids[1]}", headers=ali).status_code == 200
    assert book(client, ali, ["LAB1"], day, 10).status_code == 201


def test_backend_restart_does_not_duplicate_the_waitlist(settings, core, make_user, admin, client, day):
    from fastapi.testclient import TestClient
    from app.main import create_app

    ali, bob = make_user("ali"), make_user("bob")
    book(client, ali, ["LAB1"], day, 10)
    book(client, bob, ["LAB1"], day, 10)
    with TestClient(create_app(settings)) as second_backend:   # same DB, same running core
        s = second_backend.get("/admin/stats", headers=admin).json()
        assert s["core"]["waiting"] == 1 and s["core"]["active"] == 1


def test_core_down_gives_503_not_a_crash(client, core, make_user, day):
    ali = make_user("ali")
    core.stop(hard=True)
    r = book(client, ali, ["LAB1"], day, 10)
    assert r.status_code == 503
    assert client.get("/health").json()["core"] == "down"
    core.start()
    assert book(client, ali, ["LAB1"], day, 10).status_code == 201   # recovers by itself

"""OWNER: Talha Ahmad (F2024266518) - Sprint 2. Many users, one slot."""
import threading

from conftest import book


def test_many_users_one_slot_exactly_one_winner(client, make_user, admin, day):
    headers = [make_user(f"u{i}") for i in range(12)]
    results = [None] * len(headers)

    def go(i):
        results[i] = book(client, headers[i], ["LAB1", "PROJ1"], day, 14).status_code

    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(headers))]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert results.count(201) == 1, results                 # one confirmed booking
    assert set(results) <= {201, 202, 409}                  # everyone else waits or is told it is full
    assert results.count(202) == 3                          # --max-waitlist 3
    stats = client.get("/admin/stats", headers=admin).json()
    assert stats["core"]["double_bookings"] == 0
    assert stats["database"]["active_bookings"] == 1


def test_opposite_order_bundles_do_not_deadlock(client, make_user, day):
    a, b = make_user("a"), make_user("b")
    out = []

    def go(h, res, hour):
        out.append(book(client, h, res, day, hour).status_code)

    ts = []
    for hour in range(8, 14):
        ts.append(threading.Thread(target=go, args=(a, ["LAB1", "LAB2"], hour)))
        ts.append(threading.Thread(target=go, args=(b, ["LAB2", "LAB1"], hour)))
    [t.start() for t in ts]
    [t.join(timeout=20) for t in ts]
    assert not any(t.is_alive() for t in ts), "deadlock"
    # Both users want the same two labs in the same hour: one wins each hour, the other waits.
    assert len(out) == 12 and out.count(201) == 6 and out.count(202) == 6, out

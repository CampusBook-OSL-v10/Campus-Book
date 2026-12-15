# Sprint 2: backend, database, crash recovery

Milestone: *Sprint 2* on our GitHub board.

Sprint 1 gave us the C++ core. Sprint 2 builds the layers around it that the proposal
lists next: the FastAPI backend with JWT, the MySQL record, the core reloading its
bookings from MySQL after a crash (risk 1 in the proposal), and `docker compose`.
The Next.js frontend is Sprint 3.

**Done when:** `docker compose up --build` starts MySQL, the core and the API; a user can
register, log in and book a bundle through `/docs`; killing the core loses no booking;
`make test` (core) and `pytest` (backend, on SQLite and MySQL) pass; CI is green.

| Owner | Task | Done by |
| --- | --- | --- |
| Talha Ahmad | SQL layer (SQLAlchemy models with the unique constraint on resource, date, hour and active, `schema.sql`); `RESTORE` and `INFO` in the core with `test_restore.sh`; `core_client.py` (one short connection per command, capped at the core's worker count) | Day 2 |
| Abdullah Afzal | Pydantic schemas; resource list/add and live calendar endpoints; admin stats and `/health` | Day 3 |
| Anas Rehman | Password hashing and JWT; `book_bundle`, cancel, waitlist sync and `restore_core`; auth, booking and waitlist endpoints | Day 4 |
| Amna Durrani | Move the C++ into `core/`; config, app wiring and test fixtures that start a real core; Dockerfiles, `docker-compose.yml`, `.env.example`; CI jobs for backend (SQLite and MySQL) and compose | Day 5 |
| Everyone | Crash drill (below), tag v0.2, write the retro | Day 6 |

## Commit order

One commit per member, in this order (each later one builds on the earlier ones):

1. Amna: move the C++ into `core/`, fix `.gitignore`
2. Talha: SQL layer, core `RESTORE`/`INFO`, core client
3. Abdullah: schemas, resource and admin endpoints
4. Anas: security, booking logic, auth and booking endpoints
5. Amna: config, app wiring, tests setup, Docker, CI, docs

The full test suite only passes after commit 5, because the app is wired together there.

## Design decisions (for the viva)

1. **The core decides, MySQL remembers.** The backend asks the core to `BOOK`; only if the
   core says `OK` does it write the booking. If MySQL's unique constraint then refuses
   (core and database disagree), the backend cancels the core's booking and answers 409.
2. **Unique constraint with a nullable `active` column.** `active` is 1 for a live booking
   and `NULL` after cancelling. SQL treats NULLs as different in a unique index, so
   cancelled rows never block a slot and two live rows can never collide.
3. **Polling instead of callbacks.** The core promotes waiters by itself but cannot call
   the backend, so the backend checks `STATUS` for waiting tickets whenever bookings, the
   calendar or a ticket are read.
4. **Restore on a new `boot` id.** `INFO` returns a start time. If it changes, the core
   restarted, and the backend runs `restore_core` before serving the request.
5. **Short connections.** The core ties up a worker per open connection, so the backend
   opens one connection per command and never more than `CORE_MAX_CONNECTIONS` at once.

## Results (measured, not promised)

| Check | Result |
| --- | --- |
| `make test` in `core/` (Sprint 1 sample + `RESTORE`/`INFO`) | pass |
| `make stress` (30 clients one slot, 24 opposite-order bundles) | pass, `double_bookings=0` |
| `pytest` in `backend/` on SQLite | 34 passed |
| same `pytest` on MariaDB 10.11 (MySQL-compatible) | 34 passed |
| `backend/sql/schema.sql` loaded into MariaDB; second live row for a slot refused, cancelled row accepted | pass |
| Live run: real core + uvicorn + MariaDB, `kill -9` the core | slot still taken after restart, waitlist re-queued |

**Not run yet** (needs the real repo and a Docker host): the GitHub Actions workflow,
`docker compose build`, and the test suite on MySQL 8.0 itself.

## Crash drill (everyone, Day 6)

```
docker compose up --build -d
# 1. register two users at http://localhost:8000/docs, book LAB1+PROJ1 as user A,
#    then book PROJ1 at the same time as user B (it answers 202, waitlisted)
docker compose kill -s KILL core && docker compose up -d core
# 2. as user B, GET /resources/LAB1/calendar?date=...  -> the slot is still booked
# 3. as user A, DELETE /bookings/{id}                  -> GET /waitlist/{ticket} for B says "granted"
```

## Retro

Facts (filled in):
- The Sprint 1 code did not build on `main`: `engine`, `thread_pool` and `util` were in
  `core/src/` while the Makefile and the other sources were in the repo root, and
  `.gitignore` still held merge-conflict markers. Sprint 2 moved everything into `core/`.
- The strict email validator rejected `admin@campusbook.local`; we use a plain format check.
- `docs/RETRO.md` from Sprint 1 was never committed.

What went well:

What went badly:

What we change in Sprint 3:

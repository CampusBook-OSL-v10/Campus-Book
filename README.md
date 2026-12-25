# CampusBook

Bundle bookings for department labs and equipment: one request for a lab together
with a projector and laptops, granted all at once or not at all.

```
Browser -> Frontend (Next.js) -> Backend (FastAPI + JWT) -> MySQL
                                                   |  Unix socket, text lines
                                            OS core (C++ daemon: campusbookd)
```

| Folder | What | Owner of the layer |
| --- | --- | --- |
| `core/` | C++17 booking daemon (pthreads, POSIX sockets). Decides who gets a slot | Sprint 1 |
| `backend/` | FastAPI: users, JWT, resources, bookings, waitlist, MySQL record, core restore | Sprint 2 |
| `frontend/` | Next.js: login, calendar, bundle booking, waitlist, admin | Sprint 3 |
| `docs/` | `protocol.md` (core protocol), `SPRINT2.md`, `SPRINT3.md` | |

## Run everything

```
cp .env.example .env            # then change every secret in it
docker compose up --build       # mysql + core + backend + frontend
# Web app: http://localhost:3000
# API and interactive docs: http://localhost:8000/docs
```
Log in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`; students and staff register
themselves with `POST /auth/register`.

Without Docker: build the core (below), start it, then
`cd backend && pip install -r requirements-dev.txt && python -m pytest` runs the API tests
(they start a real `campusbookd` themselves).

## Backend API (full, interactive version at `/docs`)

| Endpoint | Who | What |
| --- | --- | --- |
| `POST /auth/register`, `POST /auth/login`, `GET /auth/me` | all | Account and JWT |
| `GET /resources`, `POST /resources` | all / admin | List, add a resource |
| `GET /resources/{code}/calendar?date=` | user | 08:00-18:00 slots, free or booked |
| `POST /bookings` | user | Bundle `{"resources":["LAB1","PROJ1"],"date":"2026-12-14","hour":10}`. `201` confirmed, `202` waitlisted, `409` taken and waitlist full |
| `GET /bookings`, `GET /bookings/{id}`, `DELETE /bookings/{id}` | owner / admin | List (`?all=true` admin), read, cancel |
| `GET /waitlist`, `GET /waitlist/{id}`, `DELETE /waitlist/{id}` | owner / admin | Tickets; reading one shows if you were promoted |
| `GET /admin/stats`, `GET /health` | admin / all | Core and database counters; liveness |

How a crash is survived: every confirmed booking and waiting ticket is also in MySQL.
The backend asks the core `INFO` on each booking request; a new `boot` value means the
core restarted empty, so the backend sends `ADDRES` for every resource, `RESTORE` for
every active booking (original ids), and re-queues the waiting tickets in their
original order. MySQL's unique constraint on `(resource, date, hour, active)` rejects a
double booking even if the core and the database ever disagree.

## OS core: `campusbookd`

A multithreaded booking daemon in C++17 for Linux, built on pthreads and POSIX
sockets. It listens on a Unix domain socket and answers one plain-text command per
line with one line. It owns all booking rules (slots, bundles, waitlists); the
FastAPI backend only talks to it over the socket.

## Build and run

```
sudo apt-get install -y g++ make netcat-openbsd      # netcat only needed for testing
cd core
make                                                  # builds ./campusbookd
make test                                             # runs tests/test_core.sh and tests/test_restore.sh
make stress                                           # many clients at once, deadlock check
./campusbookd --socket /tmp/cb.sock --resources tests/resources.txt &
printf 'PING\nBOOK 7 LAB1,PROJ1 2026-12-14 10\nSTATS\n' | nc -U -N /tmp/cb.sock
```

Expected: `PONG`, `OK 1`, then a `STATS` line. Stop with `kill -TERM` (or Ctrl-C);
the daemon finishes cleanly and removes its socket file.

### Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--socket PATH` | `/tmp/campusbook.sock` | Unix socket to listen on |
| `--socket-mode OCTAL` | `0660` | Permissions of the socket file |
| `--tcp PORT` | off | Listen on TCP instead (fallback if the socket is awkward in Docker) |
| `--bind ADDR` | `127.0.0.1` | TCP bind address |
| `--workers N` | `4` | Worker threads, 1-64 |
| `--resources FILE` | none | One resource id per line, `#` starts a comment |
| `--max-waitlist N` | `10` | Waiting requests allowed per slot, then `FULL` |
| `--idle-timeout SEC` | `30` | Drop clients that send nothing for this long |
| `--quiet` / `--verbose` | | Only errors / log every request and reply |
| `--unsafe-no-locks` | off | Demo only: disable booking locks to show double bookings |
| `--race-delay-us N` | `0` | Demo only: sleep between the free-check and the claim |

## Protocol

Commands are case-insensitive. A line over 1024 bytes gets `ERR LINE_TOO_LONG` and
the connection closes. Slots are one hour, start hours 8 to 17 (08:00 to 18:00).
User id `0` is an admin who may cancel or leave for anyone.

| Command | Reply |
| --- | --- |
| `PING` | `PONG` |
| `BOOK <user> <res[,res...]> <YYYY-MM-DD> <hour>` | `OK <booking>` / `WAITLIST <ticket>` / `FULL` / `ERR ...` |
| `CANCEL <user> <booking>` | `OK` / `ERR NOTFOUND` / `ERR FORBIDDEN` |
| `STATUS <ticket>` | `WAITING` / `OK <booking>` (promoted) / `CANCELLED` / `ERR NOTFOUND` |
| `LEAVE <user> <ticket>` | `OK` / `ERR NOTFOUND` / `ERR FORBIDDEN` / `ERR NOT_WAITING` |
| `SHOW <resource> <date>` | `OK <count> <hour>:<booking> ...` |
| `RESOURCES` | `OK <count> <id> ...` |
| `ADDRES <id>` | `OK` / `ERR EXISTS` |
| `RESTORE <booking> <user> <res[,res...]> <date> <hour>` | `OK` / `ERR EXISTS` / `ERR CONFLICT` / `ERR ...` (Sprint 2) |
| `INFO` | `OK boot=<ms> pid=<pid> protocol=2` (Sprint 2) |
| `STATS` | `OK resources=.. active=.. waiting=.. granted=.. cancelled=.. double_bookings=.. locks=on\|off` |
| `QUIT` | `OK BYE`, then the server closes the connection |

Error replies: `ERR BAD_ARGS <why>`, `ERR BAD_DATE`, `ERR BAD_HOUR`,
`ERR UNKNOWN_RESOURCE <id>`, `ERR UNKNOWN_COMMAND`, `ERR EMPTY`, `ERR BUSY`.

A bundle (`BOOK 7 LAB1,PROJ1 ...`) is granted all at once or not at all. A request
that cannot be granted gets a **ticket** (separate numbering from booking ids).
Poll `STATUS <ticket>`: when a cancel frees the slot the first waiter that can be
fully satisfied becomes `OK <booking>`.

## How it avoids deadlock and double booking

1. Every resource has a `booking_lock`. A bundle takes the locks of all its
   resources in ascending id order (the parser sorts the list), so two bundles can
   never wait on each other in a circle.
2. Small "leaf" locks (`table_lock_`, bookings, tickets, registry) are each taken
   alone and never nested.
3. A waiter is queued before the locks are released, so a cancel cannot free the
   slot in the gap and leave the waiter stuck.
4. `CANCEL` frees slots under the locks, releases them, and only then promotes
   waiters (promoting while holding locks would break the lock order).

## Who built what (Sprint 1)

All Sprint 1 files are in `core/`.

| Owner | Day | Files |
| --- | --- | --- |
| Talha Ahmad (F2024266518) | 2 | `server.h`, `server.cpp` (socket, bind, listen, accept, read, write), `protocol.h`, `protocol.cpp` (parsing), `main.cpp` (options, `sigaction` shutdown) |
| Abdullah Afzal (F2024266059) | 3 | `resource.h`, `resource.cpp` (resource, slot map, waitlist) |
| Amna Durrani (F2024266095) | 4 | `Makefile`, `.github/workflows/ci.yml`, `tests/sample_input.txt`, `tests/expected_output.txt`, `tests/resources.txt`, `tests/test_core.sh` |
| Anas Rehman (F2024266098) | 5 | `thread_pool.h`, `thread_pool.cpp` (worker pool, condition variable), `engine.h`, `engine.cpp` (bundle booking, ordered locks, cancel, promotion) |
| Shared | | `util.h`, `util.cpp` (logging, mutex and condvar wrappers), `README.md`, `.gitignore` |
| Everyone | 6 | `scripts/stress.sh` (done), `docs/RETRO.md` (facts drafted, your opinions blank), `v0.1` tag (needs the repo) |

Other files: `docs/protocol.md` (full protocol), `core/scripts/run.sh` (build and run the
daemon with the sample resources).

## Who built what (Sprint 2)

Each member's files are one commit (see `docs/SPRINT2.md`, "Commit order").

| Owner | Files |
| --- | --- |
| Talha Ahmad (F2024266518) | **SQL layer:** `backend/app/db.py`, `models.py` (tables, unique slot constraint), `backend/sql/schema.sql`, `backend/scripts/dump_schema.py`, `tests/test_models.py`. **Core:** `core/engine.cpp` + `engine.h` (`RESTORE`, `INFO`), `core/tests/test_restore.sh`, `docs/protocol.md`. **Client:** `backend/app/core_client.py`, `tests/test_restore.py`, `tests/test_concurrency.py` |
| Abdullah Afzal (F2024266059) | `backend/app/schemas.py`, `routers/resources.py` (list, add, live calendar), `routers/admin.py` (admin stats, `/health`), `tests/test_resources.py`, `tests/test_admin.py` |
| Anas Rehman (F2024266098) | `backend/app/security.py` (password hashing, JWT), `deps.py`, `services.py` (bundle booking, cancel, waitlist sync, `restore_core`), `errors.py`, `routers/auth.py`, `routers/bookings.py` (bookings and waitlist), `tests/test_auth.py`, `tests/test_bookings.py` |
| Amna Durrani (F2024266095) | Moving the Sprint 1 C++ into `core/` and fixing `.gitignore`; `backend/app/config.py`, `main.py`, `tests/conftest.py`, `pytest.ini`, `requirements*.txt`; `docker-compose.yml`, `core/Dockerfile`, `backend/Dockerfile`, `.env.example`, `.github/workflows/ci.yml`; `README.md`, `docs/SPRINT2.md` |

## Frontend without Docker

With the core and the backend (port 8000) already running:

```
cd frontend
npm ci
npm run dev                       # http://localhost:3000
BACKEND_URL=http://host:8000 npm run dev   # if the API is elsewhere
```

`npm run e2e` runs the browser test against a running stack (needs `ADMIN_PASSWORD`, and
once: `npx playwright install chromium`).

| Page | What |
| --- | --- |
| `/login` | Log in or register |
| `/` | Calendar of all resources; pick cells in one time row to book a bundle or join the waitlist |
| `/bookings` | Own bookings and waitlist tickets; cancel or leave |
| `/admin` | Counters, add a resource, cancel any booking |

## Demo: why the locks matter

```
cd core && ./campusbookd --socket /tmp/cb.sock --resources tests/resources.txt --race-delay-us 2000 --unsafe-no-locks &
# fire 30 clients at the same slot, then:
printf 'STATS\n' | nc -U -N /tmp/cb.sock      # double_bookings is greater than 0
```
Run the same without `--unsafe-no-locks` and `double_bookings` stays 0.

## Known limits

- A connection holds one worker thread for as long as it stays open (idle clients
  are dropped after `--idle-timeout`). The backend should not keep more idle
  connections than `--workers`.
- The core keeps state in memory only; the backend refills it from MySQL (see above).
  If the backend itself crashes halfway through a restore, waiting tickets are not
  re-queued on the next attempt (bookings are, because `RESTORE` is idempotent).
- The waitlist only changes in the database when someone reads bookings, the calendar
  or a ticket (the core cannot call the backend). A promotion therefore shows up on the
  next read, not instantly.
- The backend assumes ONE API process. Waitlist syncing is serialised with an in-process
  lock; running several uvicorn workers would need a database lock instead.
- Tickets and bookings are numbered separately. A waitlisted request only gets a
  booking id once it is promoted.

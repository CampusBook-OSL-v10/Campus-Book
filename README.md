# CampusBook - OS core (`campusbookd`)

A multithreaded booking daemon in C++17 for Linux, built on pthreads and POSIX
sockets. It listens on a Unix domain socket and answers one plain-text command per
line with one line. It owns all booking rules (slots, bundles, waitlists); the
FastAPI backend only talks to it over the socket.

## Build and run

```
sudo apt-get install -y g++ make netcat-openbsd      # netcat only needed for testing
make                                                  # builds ./campusbookd
make test                                             # runs tests/test_core.sh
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

| Owner | Day | Files |
| --- | --- | --- |
| Talha Ahmad (F2024266518) | 2 | `server.h`, `server.cpp` (socket, bind, listen, accept, read, write), `protocol.h`, `protocol.cpp` (parsing), `main.cpp` (options, `sigaction` shutdown) |
| Abdullah Afzal (F2024266059) | 3 | `resource.h`, `resource.cpp` (resource, slot map, waitlist) |
| Amna Durrani (F2024266095) | 4 | `Makefile`, `.github/workflows/ci.yml`, `tests/sample_input.txt`, `tests/expected_output.txt`, `tests/resources.txt`, `tests/test_core.sh` |
| Anas Rehman (F2024266098) | 5 | `thread_pool.h`, `thread_pool.cpp` (worker pool, condition variable), `engine.h`, `engine.cpp` (bundle booking, ordered locks, cancel, promotion) |
| Shared | | `util.h`, `util.cpp` (logging, mutex and condvar wrappers), `README.md`, `.gitignore` |
| Everyone | 6 | `scripts/stress.sh` (done), `docs/RETRO.md` (facts drafted, your opinions blank), `v0.1` tag (needs the repo) |

Other files: `docs/protocol.md` (full protocol), `scripts/run.sh` (build and run the
daemon with the sample resources).

## Demo: why the locks matter

```
./campusbookd --socket /tmp/cb.sock --resources tests/resources.txt --race-delay-us 2000 --unsafe-no-locks &
# fire 30 clients at the same slot, then:
printf 'STATS\n' | nc -U -N /tmp/cb.sock      # double_bookings is greater than 0
```
Run the same without `--unsafe-no-locks` and `double_bookings` stays 0.

## Known limits

- A connection holds one worker thread for as long as it stays open (idle clients
  are dropped after `--idle-timeout`). The backend should not keep more idle
  connections than `--workers`.
- State is in memory only. Reloading bookings from MySQL after a restart is not
  built yet.
- Tickets and bookings are numbered separately. A waitlisted request only gets a
  booking id once it is promoted.

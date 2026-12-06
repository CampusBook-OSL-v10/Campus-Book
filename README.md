# CampusBook

Lab and equipment booking for university departments that **never double-books**, even when hundreds of students ask for the same slot at the same moment.

**Live:** _(added in Sprint 4)_ &nbsp;&nbsp; **Demo video:** _(added in Sprint 4)_

![CI](../../actions/workflows/ci.yml/badge.svg)

<!-- ![Main screen](docs/screenshots/main.png)  add in Sprint 3 -->

## Features

Status after Sprint 1: the OS core is done; backend, database and web screens follow in Sprints 2 and 3.

- [x] Booking daemon with a worker thread pool and a Unix-socket text protocol
- [x] **Bundle booking**: lab + projector + laptops granted all at once or not at all
- [x] FIFO waitlist with automatic promotion when a booking is cancelled
- [ ] REST API, login, MySQL storage (Sprint 2)
- [ ] Calendar, booking and admin screens (Sprint 3)
- [ ] Public deployment and measured results (Sprint 4)

## How the OS core works

`core/` is a C++17 daemon (`campusbookd`) that keeps every resource's booking state in memory and serves many clients at once.

```
accept loop (main thread)             worker threads (pthread pool)
 poll -> accept4 --fd--> [bounded queue] --> cb-worker-0 .. N
                          mutex + condvar     read line -> Engine::execute -> reply line
```

| Concept from the lab | Where it is used |
|---|---|
| Sockets, `bind/listen/accept4`, `poll`, `recv/send` | `src/server.cpp` |
| Threads: `pthread_create/join`, thread pool | `src/thread_pool.cpp` |
| Mutexes and condition variables (producer-consumer) | work queue in `thread_pool.cpp`; per-resource locks in `resource.h` / `engine.cpp` |
| Deadlock prevention (fixed lock order breaks circular wait) | `Engine::lock_all`, `parse_resource_list` |
| Signals: `sigaction` for graceful shutdown | `install_signal_handlers` |
| Race conditions vs data races | `--unsafe-no-locks` demo; ThreadSanitizer in CI |

Full protocol: [`docs/protocol.md`](docs/protocol.md). Design decisions and known limits: [`docs/design-notes.md`](docs/design-notes.md).

## Architecture

```
Browser --HTTPS--> Frontend (Next.js) --REST+JWT--> Backend (FastAPI) --> Database (MySQL)
                                                          |
                                           Unix socket, text lines
                                                          v
                                           OS core (C++ booking daemon)
```

The browser never talks to the core directly. See [`docs/proposal.md`](docs/proposal.md).

## Results

_(Sprint 4: numbers measured on the deployed server.)_ Local result so far, 500 simultaneous requests for 20 slots:

| Locks | OK | Double bookings |
|---|---|---|
| on | 20 | **0** |
| off (`--unsafe-no-locks`) | 16-22 | 2-15, depending on timing |

## Run it locally

Needs Linux, `g++` (C++17), `make`, `python3`.

```bash
git clone <repo-url> && cd campusbook
make -C core                  # builds core/build/campusbookd and cbclient
make -C core test             # functional + robustness + concurrency tests
./scripts/demo-sprint1.sh     # guided demo

# by hand
./core/build/campusbookd --socket /tmp/cb.sock --resources core/resources.conf &
./core/build/cbclient --socket /tmp/cb.sock --echo < core/tests/sample_input.txt
```

Extra checks: `VALGRIND=1 core/tests/test_core.sh`, `make -C core SAN=thread` (then `BUILD=build-tsan core/tests/test_core.sh`), `SAN=address` likewise.
The full stack with `docker compose up` arrives in Sprint 3.

## Tech stack

C++17, pthreads, POSIX sockets, Make, GitHub Actions, valgrind, ASan/UBSan/TSan. Planned: Next.js, FastAPI, MySQL, Docker Compose.

## Team

| Name | Built | GitHub |
|---|---|---|
| Talha Ahmad | Socket server, signals and shutdown, deployment | [@TalhaAhmad1144](https://github.com/TalhaAhmad1144) |
| Abdullah Afzal | Slots, booking, cancel, waitlist | [@AbdullahAfzal059](https://github.com/AbdullahAfzal059) |
| Anas Rehman | Thread pool, bundle locking, deadlock freedom | [@AnasRehman2768](https://github.com/AnasRehman2768) |
| Amna Durrani | Build, CI, tests, documentation | [@AmnaDurrani095](https://github.com/AmnaDurrani095) |

## AI usage

- **Claude (Anthropic)** helped draft the Sprint 1 core skeleton, the test scripts, the CI workflow and the planning documents, and helped interpret ThreadSanitizer output.
- Every team member reads and runs the code they commit and can explain it (`docs/viva-guide.md`). Improvements after the first commit are written and reviewed by the team through pull requests.

_Update this section whenever the tools or how you use them change._

## Licence

MIT, see [LICENSE](LICENSE).

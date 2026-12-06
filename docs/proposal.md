# Proposal - CampusBook (OS Lab Section v10)

**Project:** P7 CampusBook, from the catalogue (Standard)

**Members:**

| **Member**     | **Roll no.** | **GitHub**        |
|----------------|--------------|-------------------|
| Talha Ahmad    | F2024266518  | @TalhaAhmad1144   |
| Abdullah Afzal | F2024266059  | @AbdullahAfzal059 |
| Anas Rehman    | F2024266098  | @AnasRehman2768   |
| Amna Durrani   | F2024266095  | @AmnaDurrani095   |

## Problem and users

Target users are students and staff of a university department who need to book labs, projectors and shared equipment, plus the lab admin who approves those bookings. Requests usually arrive by message or on paper, so nobody can see what is already taken. Near assignment and exam deadlines many people ask for the same slot at the same moment, and the result is double bookings and arguments at the lab door. CampusBook gives every resource one live calendar, and a booking is confirmed only if the slot is genuinely free.

## What makes ours different

Our product is built around **bundle bookings**: one request for a lab together with a projector and a set of laptops, which is how real sessions are booked. A bundle is granted all at once or not at all, so a user is never left holding half of what they need. A team on the same project that picks a different user group (for example sports facilities) will have different screens, rules and data. Ours is specifically department labs and equipment.

## OS core

**Language and form:** C++ on Linux, built with a Makefile, running as a long-lived daemon.

**Why a daemon:** the core keeps every resource's booking state in memory and must serve many requests at once, so a start-and-exit child process would lose that state on every call.

**Communication:** the FastAPI backend connects over a Unix domain socket and sends one plain-text command per line, for example BOOK 7 LAB1,PROJ2 2026-12-14 10. The core answers with one line: OK 311, WAITLIST 4 or FULL. Plain text means we need no JSON library in C++. If a shared socket file causes trouble in Docker, we fall back to a TCP port on the internal compose network.

**System calls and primitives:**

- socket, bind, listen, accept, read, write for the socket server

- pthread_create for a fixed pool of worker threads that take accepted connections from a queue

- pthread_mutex_lock / unlock for per-resource locks, and pthread_cond_wait / signal for the waitlist and the work queue

- sigaction for graceful shutdown on SIGTERM and SIGINT

**Data structures:**

- A std::unordered_map from resource id to a Resource record that holds its own mutex

- Time is split into fixed one-hour slots (08:00 to 18:00), so each resource keeps a std::map from (date, hour) to booking id, plus a FIFO std::queue waitlist per slot

**Algorithms:**

1.  **Per-resource locking.** Each resource has its own lock, so bookings on different resources do not block each other.

2.  **Fixed lock order.** A request for several resources locks them in ascending resource id. This removes circular wait, so two bundle requests cannot deadlock.

3.  **Waitlist promotion.** When a booking is cancelled, the core gives the slot to the first request waiting in that slot's queue.

## Architecture

```
Browser
   |  HTTPS
Frontend (Next.js)
   |  REST + JWT
Backend (Python FastAPI)  ------------>  Database (MySQL)
   |  Unix socket, text lines
OS core (C++ booking daemon)
```

All five layers run from one `docker compose up` on a Linux host.
The browser never talks to the core directly.

## Stack and hosting

- **Frontend: Next.js.** Simple pages and routing for the calendar, booking and admin screens.

- **Backend: Python FastAPI.** Quick to write, with a built-in /docs page for testing endpoints.

- **Database: MySQL.** Bookings are relational, and a unique constraint on resource and slot blocks double bookings.

- **OS core: C++ with pthreads and POSIX sockets**, built with a Makefile.

- **CI: GitHub Actions** builds the core and runs the API tests on every pull request.

- **Hosting: Docker Compose** on a Linux container host, since we need no root. We will confirm the exact free host during Sprint 1.

## Risks

1.  **Core and database disagree** after a crash. *Fallback:* the unique constraint on resource and slot rejects double bookings, and the core reloads active bookings from MySQL on start.

2.  **The core takes longer than one week.** *Fallback:* move the waitlist into MySQL, ordered by request time, so the core only books, cancels and locks.

## Sprint 1 plan

Milestone: *Sprint 1* on our GitHub board (link to be added once the repository exists).

**Done when:** make builds the core, test_core.sh passes on sample input, and CI is green.

| **Owner**      | **Task**                                                                                  | **Done by** |
|----------------|-------------------------------------------------------------------------------------------|-------------|
| Talha Ahmad    | Unix socket server that reads one text line and replies with one line; test it with nc -U | Day 2       |
| Abdullah Afzal | Resource and slot data structures, with BOOK and CANCEL for one resource                  | Day 3       |
| Amna Durrani   | Makefile, GitHub Actions build, sample_input.txt and test_core.sh that checks the output  | Day 4       |
| Anas Rehman    | Worker thread pool, per-resource mutex, and BOOK for several resources locked in id order | Day 5       |
| Everyone       | Try two clients at once, tag v0.1, write the retro                                        | Day 6       |

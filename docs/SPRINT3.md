# Sprint 3: web frontend

The Next.js layer from the proposal, joined to `docker compose`.

**Done when:** a user can register, log in, book a bundle, join and leave a waitlist and
cancel from the browser; an admin can add a resource and cancel any booking;
`docker compose up --build` serves it on port 3000; the browser test passes in CI.

## Design decisions

1. **One origin.** The browser calls `/api/...` on Next.js, which forwards to FastAPI
   (`app/api/[...path]/route.js`). No CORS setup, and only the web port needs publishing.
2. **Bundle = one time row.** Cells picked in one row are sent as one `POST /bookings`,
   so the core's all-or-nothing rule applies unchanged.
3. **Polling.** Calendar and bookings reload every 10 s, matching the backend's
   read-time waitlist sync.
4. **Token in `localStorage`.** Simple; a script injected into the page could read it.
   An httpOnly cookie is the stronger option.

## Known gaps

- The proposal says the lab admin **approves** bookings. No sprint so far has an approval
  step: a free slot is confirmed at once. Adding it needs a `pending` state in the core
  or the backend.
- The API accepts an earlier hour of the current day; only the web page blocks it.
- The admin table shows user ids, not names (the API does not return names).
- No HTTPS. Put a TLS proxy in front when hosting.
- The free hosting provider named in the proposal is still not chosen.

## Retro

What went well:

What went badly:

## Results (2026-12-22)

| Check | Result |
| --- | --- |
| `make test`, `make stress` in `core/` | pass |
| `pytest` in `backend/` on SQLite and MariaDB | 34 passed on each |
| `npm run build`; `npm audit --omit=dev` | pass; 0 vulnerabilities |
| `npm run e2e` against core + backend + MariaDB + Next.js | 10 of 10 checks pass |
| `kill -9` the core, then book the same slot again | waitlisted, so the booking survived |
| `docker compose config` | valid |

**Not run:** `docker compose up --build` (no access to Docker Hub where this was built),
MySQL 8.0 itself, and the GitHub Actions workflow.

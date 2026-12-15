# campusbookd protocol

Text over a Unix domain socket (or TCP with `--tcp`). One request per line, ended by
`\n` (a trailing `\r` is ignored). The server sends exactly one reply line per request.
Verbs are case-insensitive. Fields are separated by spaces or tabs. A request longer
than 1024 bytes gets `ERR LINE_TOO_LONG` and the connection is closed.

## Values

| Field | Rule |
| --- | --- |
| `user` | integer 1 to 1,000,000,000. `0` is the admin user for `CANCEL` and `LEAVE` only |
| `res` | letters, digits, `_`, `-`, 1 to 32 characters. A bundle is a comma list, at most 8, no duplicates |
| `date` | `YYYY-MM-DD`, years 2000 to 2100, real calendar dates only (`2026-02-30` is rejected) |
| `hour` | slot start hour 8 to 17 (08:00 to 18:00), one-hour slots |
| `booking`, `ticket` | positive integers. Two separate counters, both start at 1 |

## Commands

### `BOOK <user> <res[,res...]> <date> <hour>`
Books every listed resource for that one slot, all or nothing.

| Reply | Meaning |
| --- | --- |
| `OK <booking>` | All resources were free and are now yours |
| `WAITLIST <ticket>` | At least one resource is taken. You are queued on the lowest-id taken resource. Nothing is held |
| `FULL` | That queue already has `--max-waitlist` entries (default 10). Nothing is held or queued |
| `ERR BAD_ARGS <why>` | Wrong field count (`usage: ...`), bad `user`, bad resource id, too many resources, or duplicate resource |
| `ERR BAD_DATE` / `ERR BAD_HOUR` | Date or hour out of range |
| `ERR UNKNOWN_RESOURCE <id>` | A resource is not registered. Nothing is held |

### `CANCEL <user> <booking>`
Frees every slot of the booking, then offers each freed slot to its waitlist.
Replies: `OK`, `ERR NOTFOUND` (unknown or already cancelled), `ERR FORBIDDEN` (not your
booking and you are not user 0), `ERR BAD_ARGS ...`.

### `STATUS <ticket>`
| Reply | Meaning |
| --- | --- |
| `WAITING` | Still queued |
| `OK <booking>` | Promoted. This is your booking id |
| `CANCELLED` | You left with `LEAVE` |
| `ERR NOTFOUND` | No such ticket (also what a `FULL` reply leaves behind) |

### `LEAVE <user> <ticket>`
Give up waiting. Replies: `OK`, `ERR NOTFOUND`, `ERR FORBIDDEN`, `ERR NOT_WAITING`
(already promoted or already left).

### `SHOW <res> <date>`
`OK <count> <hour>:<booking> ...` for the taken slots that day, ordered by hour.
`OK 0` when none. Errors: `ERR UNKNOWN_RESOURCE <id>`, `ERR BAD_DATE`.

### Admin and diagnostics
| Command | Reply |
| --- | --- |
| `PING` | `PONG` |
| `RESOURCES` | `OK <count> <id> ...` sorted by id |
| `ADDRES <id>` | `OK`, or `ERR EXISTS`, or `ERR BAD_ARGS resource` |
| `STATS` | `OK resources=N active=N waiting=N granted=N cancelled=N double_bookings=N locks=on\|off` |
| `QUIT` | `OK BYE`, then the server closes the connection |
| `INFO` | `OK boot=<ms since epoch> pid=<pid> protocol=2`. `boot` changes on every start, so the backend can tell the core restarted |

### `RESTORE <booking> <user> <res[,res...]> <date> <hour>` (Sprint 2)
Puts a booking that is stored in MySQL back into a freshly started core under its
ORIGINAL id. Same validation as `BOOK`, but it never waitlists, and the booking
counter is raised to at least `<booking>` so new bookings never reuse the id.

| Reply | Meaning |
| --- | --- |
| `OK` | Booking restored |
| `ERR EXISTS` | That booking id is already in memory (nothing changed) |
| `ERR CONFLICT` | A resource is already taken in that slot (nothing changed) |
| `ERR BAD_ARGS ...` / `ERR BAD_DATE` / `ERR BAD_HOUR` / `ERR UNKNOWN_RESOURCE <id>` | As for `BOOK` |

Other replies: `ERR EMPTY` (blank line), `ERR UNKNOWN_COMMAND`, `ERR BUSY` (worker queue
full, connection closed).

## Waitlist rules
- FIFO per slot, kept on the lowest-id resource that blocks the request.
- When a slot frees, the first waiter is retried. If it also needs another resource that
  is still taken, it moves to the front of that resource's queue (keeps its place) and
  the next waiter is tried.
- `LEAVE` marks the ticket cancelled. The queue entry is dropped when it reaches the front.

## Example
```
> BOOK 7 LAB1,PROJ2 2026-12-14 10
< OK 1
> BOOK 8 LAB1 2026-12-14 10
< WAITLIST 1
> CANCEL 7 1
< OK
> STATUS 1
< OK 2
```

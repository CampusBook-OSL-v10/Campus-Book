#!/usr/bin/env bash
# ============================================================================
# OWNER: Talha Ahmad (F2024266518)  -  Sprint 2
# Checks the RESTORE command: a booking stored in MySQL can be put back into a
# freshly started core under its original id, and new bookings never reuse it.
# ============================================================================
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/campusbookd"
TMP="$(mktemp -d)"
SOCK="$TMP/core.sock"
PID=""
cleanup() { [ -n "$PID" ] && { kill -KILL "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; }; rm -rf "$TMP"; }
trap cleanup EXIT
fail() { echo "FAIL: $*"; exit 1; }

"$BIN" --socket "$SOCK" --resources "$ROOT/tests/resources.txt" --quiet 2>/dev/null &
PID=$!
for _ in $(seq 1 50); do [ -S "$SOCK" ] && break; sleep 0.1; done
[ -S "$SOCK" ] || fail "no socket"

cat > "$TMP/in.txt" <<'IN'
RESTORE 41 7 LAB1,PROJ1 2026-12-14 10
RESTORE 41 7 LAB2 2026-12-14 11
RESTORE 42 8 PROJ1 2026-12-14 10
RESTORE 43 8 NOPE 2026-12-14 10
RESTORE 44 8 LAB1 2026-12-14 99
RESTORE x 8 LAB1 2026-12-14 9
SHOW LAB1 2026-12-14
BOOK 9 LAB1 2026-12-14 10
BOOK 9 LAB1 2026-12-14 12
CANCEL 7 41
STATUS 1
QUIT
IN
timeout 15 nc -U -N "$SOCK" < "$TMP/in.txt" > "$TMP/out.txt"

cat > "$TMP/want.txt" <<'WANT'
OK
ERR EXISTS
ERR CONFLICT
ERR UNKNOWN_RESOURCE NOPE
ERR BAD_HOUR
ERR BAD_ARGS booking
OK 1 10:41
WAITLIST 1
OK 42
OK
OK 43
OK BYE
WANT
diff -u "$TMP/want.txt" "$TMP/out.txt" || fail "RESTORE replies differ"
printf 'INFO\nQUIT\n' | timeout 5 nc -U -N "$SOCK" | head -1 | grep -Eq '^OK boot=[0-9]+ pid=[0-9]+ protocol=2$' \
  || fail "INFO reply malformed"
echo "PASS: RESTORE keeps ids, rejects conflicts, new booking ids start after it"

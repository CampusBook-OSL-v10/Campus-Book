#!/usr/bin/env bash
# ============================================================================
# Day 6 (everyone): "try two clients at once". Self-contained stress test.
#
#   scripts/stress.sh [clients=30]
#
# Starts its own daemon on a temp socket, then checks two things:
#
# 1. SAME-SLOT RACE. N clients book the same slot at the same moment, with a
#    2 ms window between "slot is free" and "claim it" to make a race likely.
#    Exactly 1 must get OK, the next --max-waitlist (5) must get WAITLIST, the
#    rest FULL, and STATS must show double_bookings=0.
# 2. DEADLOCK. Bundles that name the same resources in opposite order are fired
#    together. Every one must get a reply, and the daemon must still answer PING.
#
# Exit 0 = both passed. Needs a built ./campusbookd and nc (netcat-openbsd).
# ============================================================================
set -u

N="${1:-30}"
CAP=5
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/campusbookd"
TMP="$(mktemp -d)"
SOCK="$TMP/core.sock"
PID=""
rc=0

cleanup() {
  if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then kill -TERM "$PID"; wait "$PID" 2>/dev/null; fi
  rm -rf "$TMP"
}
trap cleanup EXIT

[ -x "$BIN" ] || { echo "FAIL: $BIN not built (run: make)"; exit 1; }
[ "$N" -gt "$((CAP + 1))" ] 2>/dev/null || { echo "usage: $0 [clients > $((CAP + 1))]"; exit 2; }

"$BIN" --socket "$SOCK" --resources "$ROOT/tests/resources.txt" \
       --max-waitlist "$CAP" --race-delay-us 20000 --workers 8 --quiet 2>"$TMP/core.log" &
PID=$!
for _ in $(seq 1 50); do [ -S "$SOCK" ] && break; sleep 0.1; done
[ -S "$SOCK" ] || { cat "$TMP/core.log"; echo "FAIL: daemon did not start"; exit 1; }

send() { printf '%s\n' "$1" | timeout 15 nc -U -N "$SOCK"; }
wait_clients() { for p in "$@"; do wait "$p" 2>/dev/null; done; }

# ---- 1. same-slot race ------------------------------------------------------
pids=()
for i in $(seq 1 "$N"); do
  send "BOOK $i LAB1,PROJ1 2026-12-14 10" > "$TMP/race_$i.out" & pids+=($!)
done
wait_clients "${pids[@]}"
cat "$TMP"/race_*.out > "$TMP/race.txt"
ok=$(grep -c '^OK ' "$TMP/race.txt")
wl=$(grep -c '^WAITLIST ' "$TMP/race.txt")
fu=$(grep -c '^FULL$' "$TMP/race.txt")
want_fu=$((N - 1 - CAP))
dbl=$(send STATS | sed -n 's/.*double_bookings=\([0-9]*\).*/\1/p')
if [ "$ok" = 1 ] && [ "$wl" = "$CAP" ] && [ "$fu" = "$want_fu" ] && [ "$dbl" = 0 ]; then
  echo "PASS: $N clients, one slot -> 1 OK, $wl WAITLIST, $fu FULL, double_bookings=0"
else
  echo "FAIL: $N clients, one slot -> $ok OK, $wl WAITLIST, $fu FULL, double_bookings=$dbl (want 1/$CAP/$want_fu/0)"
  rc=1
fi

# ---- 2. opposite-order bundles ---------------------------------------------
pids=()
for i in $(seq 1 24); do
  hour=$((8 + i % 10))
  if [ $((i % 2)) = 0 ]; then res="LAB2,PROJ2,LAP1"; else res="LAP1,PROJ2,LAB2"; fi
  send "BOOK $i $res 2026-12-20 $hour" > "$TMP/dl_$i.out" & pids+=($!)
done
wait_clients "${pids[@]}"
cat "$TMP"/dl_*.out > "$TMP/dl.txt"
total=$(wc -l < "$TMP/dl.txt")
valid=$(grep -cE '^(OK [0-9]+|WAITLIST [0-9]+|FULL)$' "$TMP/dl.txt")
if [ "$total" = 24 ] && [ "$valid" = 24 ]; then
  echo "PASS: 24 opposite-order bundles all answered, no deadlock"
else
  echo "FAIL: bundles -> $total replies, $valid valid (want 24/24; possible deadlock)"
  rc=1
fi

[ "$(send PING)" = "PONG" ] && echo "PASS: daemon still responsive" || { echo "FAIL: daemon unresponsive after load"; rc=1; }
exit $rc

#!/usr/bin/env bash
# ============================================================================
# OWNER: Amna Durrani (F2024266095)  -  Sprint 1 task, due Day 4
#
# Starts campusbookd on a temporary Unix socket, sends tests/sample_input.txt
# through `nc -U`, and diffs the replies against tests/expected_output.txt.
# Then checks that SIGTERM shuts the daemon down cleanly and removes the socket.
#
# Exit 0 = every check passed, non-zero = something failed.
# Needs: bash, nc (netcat-openbsd, for -U and -N), diff, timeout.
# ============================================================================
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/campusbookd"
TMP="$(mktemp -d)"
SOCK="$TMP/core.sock"
PID=""

cleanup() {
  if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
    kill -KILL "$PID" 2>/dev/null
    wait "$PID" 2>/dev/null
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT

fail() { echo "FAIL: $*"; exit 1; }

command -v nc >/dev/null || fail "nc not installed (apt-get install netcat-openbsd)"
[ -x "$BIN" ] || fail "$BIN not built (run: make)"

# --max-waitlist 2 so the sample can reach the FULL reply with only 3 clients.
"$BIN" --socket "$SOCK" --resources "$ROOT/tests/resources.txt" \
       --max-waitlist 2 --quiet 2>"$TMP/core.log" &
PID=$!

for _ in $(seq 1 50); do
  [ -S "$SOCK" ] && break
  kill -0 "$PID" 2>/dev/null || { cat "$TMP/core.log"; fail "daemon exited during startup"; }
  sleep 0.1
done
[ -S "$SOCK" ] || { cat "$TMP/core.log"; fail "no socket at $SOCK after 5 s"; }

# -N: shut down the write side at end of input. The sample ends with QUIT, so the
# daemon closes first; `timeout` guards against a hang either way.
timeout 15 nc -U -N "$SOCK" < "$ROOT/tests/sample_input.txt" > "$TMP/actual.txt"

LINES_IN=$(wc -l < "$ROOT/tests/sample_input.txt")
LINES_OUT=$(wc -l < "$TMP/actual.txt")
if diff -u "$ROOT/tests/expected_output.txt" "$TMP/actual.txt"; then
  echo "PASS: $LINES_OUT/$LINES_IN replies match tests/expected_output.txt"
else
  echo "FAIL: replies differ (expected on '-', actual on '+')"
  exit 1
fi

# Graceful shutdown: SIGTERM must stop the daemon (exit 0) and remove the socket file.
kill -TERM "$PID"
for _ in $(seq 1 50); do
  kill -0 "$PID" 2>/dev/null || break
  sleep 0.1
done
kill -0 "$PID" 2>/dev/null && fail "daemon still running 5 s after SIGTERM"
wait "$PID"; RC=$?
PID=""
[ "$RC" = 0 ] || fail "daemon exited with status $RC after SIGTERM (expected 0)"
[ ! -e "$SOCK" ] || fail "socket file left behind after shutdown"
echo "PASS: SIGTERM -> exit 0, socket file removed"

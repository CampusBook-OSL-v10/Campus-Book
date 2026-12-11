#!/usr/bin/env bash
# Build if needed, then run the daemon in the foreground with the sample resources.
#   scripts/run.sh [extra campusbookd options]      e.g.  scripts/run.sh --verbose --workers 8
# Stop with Ctrl-C (clean shutdown, socket file removed).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
make -s
exec ./campusbookd --socket "${CB_SOCKET:-/tmp/campusbook.sock}" \
                   --resources tests/resources.txt "$@"

"""Client for the C++ booking daemon (campusbookd).

OWNER: Talha Ahmad (F2024266518) - Sprint 2.

One short connection per command: connect, send one line, read one line, close. The
core keeps a worker thread busy for as long as a connection stays open, so we never
hold idle connections, and a semaphore keeps us at or under the core's --workers.
"""
from __future__ import annotations

import socket
import threading


class CoreUnavailable(Exception):
    """Cannot reach the core (not started, crashed, timeout)."""


class CoreError(Exception):
    """The core answered `ERR <code> ...`."""

    def __init__(self, reply: str):
        super().__init__(reply)
        parts = reply.split(" ", 2)
        self.code = parts[1] if len(parts) > 1 else "UNKNOWN"
        self.reply = reply


class CoreClient:
    def __init__(self, socket_path: str = "", tcp: str = "", timeout: float = 5.0, max_connections: int = 4):
        self.socket_path = socket_path
        self.tcp = tcp
        self.timeout = timeout
        self._slots = threading.BoundedSemaphore(max(1, max_connections))

    # ------------------------------------------------------------- transport --
    def _connect(self) -> socket.socket:
        if self.tcp:
            host, _, port = self.tcp.rpartition(":")
            s = socket.create_connection((host or "127.0.0.1", int(port)), timeout=self.timeout)
        else:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(self.timeout)
            s.connect(self.socket_path)
        return s

    def raw(self, line: str) -> str:
        """Send one command line, return the one reply line (no newline)."""
        if "\n" in line or "\r" in line:
            raise ValueError("a command must be a single line")
        with self._slots:
            try:
                s = self._connect()
                try:
                    s.sendall(line.encode() + b"\n")
                    buf = b""
                    while b"\n" not in buf:
                        chunk = s.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                finally:
                    s.close()
            except (OSError, socket.timeout) as exc:
                raise CoreUnavailable(str(exc)) from exc
        if not buf:
            raise CoreUnavailable("core closed the connection without a reply")
        return buf.split(b"\n", 1)[0].decode().rstrip("\r")

    def _ok(self, line: str) -> str:
        reply = self.raw(line)
        if reply.startswith("ERR"):
            raise CoreError(reply)
        return reply

    # --------------------------------------------------------------- commands --
    def ping(self) -> bool:
        return self.raw("PING") == "PONG"

    def info(self) -> dict[str, str]:
        return _kv(self._ok("INFO"))

    def stats(self) -> dict[str, int | str]:
        return {k: int(v) if v.isdigit() else v for k, v in _kv(self._ok("STATS")).items()}

    def addres(self, code: str) -> bool:
        """True if added, False if the core already had it."""
        try:
            self._ok(f"ADDRES {code}")
            return True
        except CoreError as e:
            if e.code == "EXISTS":
                return False
            raise

    def book(self, user: int, codes: list[str], day: str, hour: int) -> tuple[str, int | None]:
        """-> ("granted", booking_id) | ("waitlisted", ticket) | ("full", None)"""
        reply = self._ok(f"BOOK {user} {','.join(codes)} {day} {hour}")
        word, _, num = reply.partition(" ")
        if word == "OK":
            return "granted", int(num)
        if word == "WAITLIST":
            return "waitlisted", int(num)
        if word == "FULL":
            return "full", None
        raise CoreError(f"ERR UNEXPECTED {reply}")

    def cancel(self, user: int, booking: int) -> str:
        """-> "ok" | "notfound". user 0 = admin. Raises CoreError(FORBIDDEN)."""
        try:
            self._ok(f"CANCEL {user} {booking}")
            return "ok"
        except CoreError as e:
            if e.code == "NOTFOUND":
                return "notfound"
            raise

    def status(self, ticket: int) -> tuple[str, int | None]:
        """-> ("waiting"|"left"|"unknown", None) | ("granted", booking_id)"""
        reply = self.raw(f"STATUS {ticket}")
        if reply == "WAITING":
            return "waiting", None
        if reply == "CANCELLED":
            return "left", None
        if reply.startswith("OK "):
            return "granted", int(reply.split()[1])
        if reply == "ERR NOTFOUND":
            return "unknown", None
        raise CoreError(reply)

    def leave(self, user: int, ticket: int) -> str:
        try:
            self._ok(f"LEAVE {user} {ticket}")
            return "ok"
        except CoreError as e:
            if e.code in ("NOTFOUND", "NOT_WAITING"):
                return e.code.lower()
            raise

    def restore(self, booking: int, user: int, codes: list[str], day: str, hour: int) -> str:
        """-> "ok" | "exists" | "conflict" """
        try:
            self._ok(f"RESTORE {booking} {user} {','.join(codes)} {day} {hour}")
            return "ok"
        except CoreError as e:
            if e.code in ("EXISTS", "CONFLICT"):
                return e.code.lower()
            raise


def _kv(reply: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in reply.split()[1:]:
        if "=" in tok:
            k, _, v = tok.partition("=")
            out[k] = v
    return out

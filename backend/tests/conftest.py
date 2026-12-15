"""Test fixtures: a REAL campusbookd process, a throw-away SQLite database, the real API.

OWNER: Amna Durrani (F2024266095) - Sprint 2.
Nothing about the core is mocked, so these tests exercise the same socket protocol
that production uses. The core binary is built with `make -C core` if it is missing.
"""
from __future__ import annotations

import os
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
CORE_BIN = ROOT / "core" / "campusbookd"

ADMIN = ("admin@test.local", "admin-pass-123")


@pytest.fixture(scope="session", autouse=True)
def build_core():
    if not CORE_BIN.exists():
        subprocess.run(["make", "-C", str(ROOT / "core")], check=True)


class CoreProcess:
    def __init__(self, sock: Path, max_waitlist: int = 3):
        self.sock, self.max_waitlist, self.proc = sock, max_waitlist, None

    def start(self):
        if self.sock.exists():
            self.sock.unlink()
        self.proc = subprocess.Popen([str(CORE_BIN), "--socket", str(self.sock), "--quiet",
                                      "--max-waitlist", str(self.max_waitlist)])
        for _ in range(100):
            if self.sock.exists():
                return
            time.sleep(0.05)
        raise RuntimeError("core did not start")

    def stop(self, hard: bool = False):
        if self.proc and self.proc.poll() is None:
            self.proc.kill() if hard else self.proc.terminate()
            self.proc.wait(timeout=10)
        time.sleep(0.05)

    def restart(self):
        """Simulate a crash: kill -9, then start a new, empty core."""
        self.stop(hard=True)
        if self.sock.exists():
            self.sock.unlink()
        self.start()


@pytest.fixture
def core(tmp_path):
    c = CoreProcess(tmp_path / "core.sock")
    c.start()
    yield c
    c.stop()


@pytest.fixture
def settings(tmp_path, core):
    # TEST_DATABASE_URL lets CI run the very same tests against a real MySQL server.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path}/test.db"
    if not url.startswith("sqlite"):
        from app.db import Base, make_engine
        import app.models  # noqa: F401  (registers the tables)
        eng = make_engine(url)
        Base.metadata.drop_all(eng)  # every test starts from empty tables
        eng.dispose()
    return Settings(database_url=url, core_socket=str(core.sock),
                    jwt_secret="test-secret", pbkdf2_iterations=1000, admin_email=ADMIN[0],
                    admin_password=ADMIN[1], core_wait_seconds=3, core_max_connections=4)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def _token(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def make_user(client):
    def make(name: str, role: str = "student") -> dict:
        email = f"{name}@test.local"
        r = client.post("/auth/register", json={"name": name, "email": email, "password": "password123", "role": role})
        assert r.status_code == 201, r.text
        return _token(client, email, "password123")
    return make


@pytest.fixture
def admin(client):
    return _token(client, *ADMIN)


@pytest.fixture
def day() -> str:
    return (date.today() + timedelta(days=7)).isoformat()


def book(client, headers, resources, day, hour):
    return client.post("/bookings", headers=headers, json={"resources": resources, "date": day, "hour": hour})

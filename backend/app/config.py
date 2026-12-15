"""Settings, read from environment variables (see .env.example in the repo root).

OWNER: Amna Durrani (F2024266095) - Sprint 2 (docker / config side).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./campusbook.db"
    # Core connection: a Unix socket path, or "host:port" in core_tcp (the Docker fallback).
    core_socket: str = "/tmp/campusbook.sock"
    core_tcp: str = ""
    core_timeout: float = 5.0
    core_max_connections: int = 4  # must stay <= the core's --workers
    core_wait_seconds: int = 20    # how long startup waits for the core
    jwt_secret: str = "dev-only-change-me"
    jwt_expire_minutes: int = 60
    pbkdf2_iterations: int = 200_000
    admin_email: str = "admin@campusbook.local"
    admin_password: str = ""       # empty = do not create an admin
    seed_resources: str = "LAB1:Computer Lab 1:lab,LAB2:Computer Lab 2:lab," \
                          "PROJ1:Projector 1:projector,PROJ2:Projector 2:projector," \
                          "LAP1:Laptop 1:laptop,LAP2:Laptop 2:laptop"
    cors_origins: tuple[str, ...] = field(default=("http://localhost:3000",))

    @staticmethod
    def from_env() -> "Settings":
        e = os.environ.get
        return Settings(
            database_url=e("DATABASE_URL", Settings.database_url),
            core_socket=e("CORE_SOCKET", Settings.core_socket),
            core_tcp=e("CORE_TCP", ""),
            core_timeout=float(e("CORE_TIMEOUT", "5")),
            core_max_connections=_int("CORE_MAX_CONNECTIONS", 4),
            core_wait_seconds=_int("CORE_WAIT_SECONDS", 20),
            jwt_secret=e("JWT_SECRET", Settings.jwt_secret),
            jwt_expire_minutes=_int("JWT_EXPIRE_MINUTES", 60),
            pbkdf2_iterations=_int("PBKDF2_ITERATIONS", 200_000),
            admin_email=e("ADMIN_EMAIL", Settings.admin_email),
            admin_password=e("ADMIN_PASSWORD", ""),
            seed_resources=e("SEED_RESOURCES", Settings.seed_resources),
            cors_origins=tuple(o.strip() for o in e("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()),
        )

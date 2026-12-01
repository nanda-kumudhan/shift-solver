"""Database configuration is only read when persistence is explicitly used."""

import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url


def database_engine(url: str | URL | None = None) -> Engine:
    value = url or os.environ.get("DATABASE_URL")
    if not value:
        raise ValueError("set DATABASE_URL for PostgreSQL persistence")
    parsed = make_url(value)
    if parsed.drivername != "postgresql+psycopg":
        raise ValueError("DATABASE_URL must use postgresql+psycopg")
    return create_engine(parsed, pool_pre_ping=True, hide_parameters=True,
                         connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"})

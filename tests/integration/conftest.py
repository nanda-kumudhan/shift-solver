import os
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy.engine import make_url

from shift_solver.database import database_engine


@pytest.fixture
def postgres_url():
    value = os.environ.get("SHIFT_SOLVER_TEST_DATABASE_URL")
    if not value:
        pytest.skip("set SHIFT_SOLVER_TEST_DATABASE_URL to enable real PostgreSQL integration tests")
    admin = database_engine(value).execution_options(isolation_level="AUTOCOMMIT")
    name = "ss_test_" + uuid4().hex
    # Only this randomly named database is removed; existing databases are untouched.
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        yield make_url(value).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.dispose()


@pytest.fixture
def db_engine(postgres_url):
    engine = database_engine(postgres_url)
    try:
        with engine.begin() as connection:
            config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()

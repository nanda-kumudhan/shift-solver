from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import inspect, text

from shift_solver.database import database_engine
from shift_solver.db_models import Base

pytestmark = pytest.mark.integration


def test_empty_database_upgrade_matches_models_and_downgrade(postgres_url):
    engine = database_engine(postgres_url)
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    try:
        with engine.begin() as connection:
            assert inspect(connection).get_table_names() == []
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            assert connection.scalar(text("select version_num from alembic_version")) == "0001"
            assert set(inspect(connection).get_table_names()) == {*Base.metadata.tables, "alembic_version"}
            command.check(config)
            period_fks = inspect(connection).get_foreign_keys("planning_periods")
            assert any(fk["name"] == "fk_period_active_version" for fk in period_fks)
            version_fks = inspect(connection).get_foreign_keys("schedule_versions")
            assert any(fk["name"] == "fk_version_disruption" for fk in version_fks)
            command.downgrade(config, "base")
            assert inspect(connection).get_table_names() == ["alembic_version"]
            command.upgrade(config, "head")
            command.check(config)
    finally:
        engine.dispose()

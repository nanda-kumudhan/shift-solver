import pytest

from shift_solver.database import database_engine


def test_missing_database_configuration(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        database_engine()


@pytest.mark.parametrize("url", ["sqlite:///:memory:", "postgresql://localhost/test"])
def test_only_psycopg_postgres_is_supported(url):
    with pytest.raises(ValueError, match="postgresql\\+psycopg"):
        database_engine(url)


def test_engine_creation_does_not_connect(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused:unused@127.0.0.1:1/unused")
    engine = database_engine()
    assert engine.dialect.name == "postgresql"
    assert engine.dialect.driver == "psycopg"
    engine.dispose()

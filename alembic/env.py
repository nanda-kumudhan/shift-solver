from alembic import context

from shift_solver.database import database_engine
from shift_solver.db_models import Base

config = context.config


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if connection := config.attributes.get("connection"):
    migrate(connection)
else:
    engine = database_engine()
    try:
        with engine.connect() as connection:
            migrate(connection)
    finally:
        engine.dispose()

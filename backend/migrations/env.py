from alembic import context
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.db.database import CONNECT_TIMEOUT_SECONDS, database_url
from app.itinerary.tables import metadata as target_metadata


def run_migrations() -> None:
    supplied_connection = context.config.attributes.get("connection")
    if supplied_connection is not None:
        context.configure(connection=supplied_connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql", target_metadata=target_metadata, literal_binds=True
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    try:
        settings = Settings()
    except ValidationError:
        raise SystemExit("Invalid database configuration.") from None
    engine = create_engine(
        database_url(settings),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    try:
        try:
            connection = engine.connect()
        except OperationalError:
            raise SystemExit("PostgreSQL connection is unavailable.") from None
        with connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()

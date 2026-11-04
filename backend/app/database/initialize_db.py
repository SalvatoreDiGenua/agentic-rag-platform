"""Idempotent PostgreSQL/pgvector schema bootstrap for the demo application.

Invoked before Uvicorn by the backend Docker image, on every container start.
Creates missing tables and upgrades the conversation schema for existing volumes.
"""
import logging

from sqlalchemy import inspect, text

from .base import Base
# Import all mapped models so Base.metadata contains the complete schema.
from . import conversation as _conversation_models  # noqa: F401
from . import document as _document_models  # noqa: F401
from ..dependencies.database import get_engine

logger = logging.getLogger(__name__)

# Serialize initialization if two backend instances start concurrently.
_SCHEMA_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext('agentic_rag_schema_bootstrap'))"


def create_tables() -> None:
    """Ensure pgvector and every mapped table exist without deleting data."""
    engine = get_engine()
    expected = set(Base.metadata.tables.keys())
    if not expected:
        raise RuntimeError("No ORM models registered; refusing empty schema bootstrap")

    with engine.begin() as connection:
        connection.execute(text(_SCHEMA_LOCK_SQL))
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

        inspector = inspect(connection)
        existing = set(inspector.get_table_names(schema="public"))
        missing = expected - existing

        if missing:
            logger.info("Creating missing PostgreSQL tables: %s", ", ".join(sorted(missing)))
            Base.metadata.create_all(bind=connection, checkfirst=True)
        else:
            logger.info("All PostgreSQL tables already present (%d tables)", len(expected))

        if "conversation_messages" in existing:
            columns = inspector.get_columns("conversation_messages", schema="public")
            if not any(column["name"] == "verification_status" for column in columns):
                connection.execute(text(
                    "ALTER TABLE public.conversation_messages "
                    "ADD COLUMN IF NOT EXISTS verification_status TEXT"
                ))
                logger.info("Added conversation_messages.verification_status")

        # Verify that the DDL actually left us with all the expected tables.
        remaining = expected - set(inspect(connection).get_table_names(schema="public"))
        if remaining:
            raise RuntimeError(
                "Database initialization incomplete; missing tables: "
                + ", ".join(sorted(remaining))
            )

    logger.info("PostgreSQL/pgvector schema ready")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    create_tables()

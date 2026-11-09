"""Create the PostgreSQL schema from the ORM models."""

from sqlalchemy import inspect, text

from ..dependencies.database import get_engine

# Register the models with Base.metadata before creating their tables.
from . import agent_settings, conversation, document, knowledge_graph  # noqa: F401
from .base import Base

ADD_RETRIEVAL_MODE = text("""
    ALTER TABLE agent_settings
    ADD COLUMN IF NOT EXISTS retrieval_mode text NOT NULL DEFAULT 'vector'
    CONSTRAINT ck_agent_settings_retrieval_mode
    CHECK (retrieval_mode IN ('vector', 'graph', 'hybrid'))
""")


def create_tables() -> None:
    with get_engine().begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=connection)
        columns = inspect(connection).get_columns("agent_settings")
        if all(column["name"] != "retrieval_mode" for column in columns):
            connection.execute(ADD_RETRIEVAL_MODE)


if __name__ == "__main__":
    create_tables()

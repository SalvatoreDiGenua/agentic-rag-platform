"""Create the PostgreSQL schema from the ORM models."""

from sqlalchemy import text

from ..dependencies.database import get_engine

# Register the models with Base.metadata before creating their tables.
from . import (  # noqa: F401
    agent_settings,
    collection,
    conversation,
    document,
    graph_checkpoint,
    ingestion,
    knowledge_graph,
)
from .base import Base


def create_tables() -> None:
    with get_engine().begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=connection)


if __name__ == "__main__":
    create_tables()

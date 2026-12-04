"""Create the PostgreSQL schema from the ORM models."""

from sqlalchemy import text

# Gli import registrano i modelli nei metadati prima di creare le tabelle.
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
from .connection import get_engine


def create_tables() -> None:
    with get_engine().begin() as connection:
        # L'estensione pgvector deve esistere prima di creare tabelle o indici che usano
        # il tipo vettoriale.
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=connection)


if __name__ == "__main__":
    create_tables()

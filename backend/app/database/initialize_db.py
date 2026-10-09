from sqlalchemy import text
from .base import Base
from .conversation import ConversationModel, ConversationMessageModel  # type: ignore
from .document import DocumentModel, DocumentPageModel, DocumentChunkModel  # type: ignore
from ..dependencies.database import get_engine

# docker exec -it agentic-rag-postgres psql -U agentic_rag -d agentic_rag
# python -m app.database.initialize_db


def create_tables():
    engine = get_engine()

    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    Base.metadata.create_all(engine)


if __name__ == "__main__":
    create_tables()

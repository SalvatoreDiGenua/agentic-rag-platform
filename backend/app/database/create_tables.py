from .base import Base
from .conversation import ConversationModel # type: ignore
from ..dependencies.config import get_settings
from ..dependencies.database import get_engine

# docker exec -it agentic-rag-postgres psql -U agentic_rag -d agentic_rag


def create_tables():
    settings = get_settings()
    engine = get_engine(settings)
    Base.metadata.create_all(engine)


if __name__ == "__main__":
    create_tables()

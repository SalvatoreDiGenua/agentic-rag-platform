from ..services.embedding_visualization import EmbeddingVisualizationService


# I chiamanti possono sostituire la proiezione degli embedding mediante una dipendenza
# FastAPI dedicata.
def get_embedding_visualization_service() -> EmbeddingVisualizationService:
    return EmbeddingVisualizationService()

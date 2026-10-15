from functools import lru_cache

from fastembed.rerank.cross_encoder import TextCrossEncoder

from ..services.reranker import FastembedRerankerService, RerankerService
from .config import get_settings


@lru_cache
def get_reranker_service() -> RerankerService | None:
    """Il modello viene scaricato e caricato una sola volta, al primo uso.
    Se RERANKER_MODEL non è impostato il reranking è disattivato (None)."""
    model_name = get_settings().reranker_model
    if not model_name:
        return None
    return FastembedRerankerService(TextCrossEncoder(model_name=model_name))

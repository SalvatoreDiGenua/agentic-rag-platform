from functools import lru_cache

import httpx

from ..config import get_settings
from ..services.reranker import OmniRouteRerankerService, RerankerService


# Il client HTTP viene riutilizzato tra richieste. Se il modello non è configurato, il
# riordino è disabilitato.
@lru_cache
def get_reranker_service() -> RerankerService | None:
    settings = get_settings()
    if not settings.reranker_model:
        return None
    return OmniRouteRerankerService(
        httpx.Client(timeout=10.0, trust_env=False),
        url=f"{settings.open_ai_url.rstrip('/')}/rerank",
        api_key=settings.omniroute_api_key,
        model=settings.reranker_model,
    )

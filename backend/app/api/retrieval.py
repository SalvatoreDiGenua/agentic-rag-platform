# L'endpoint esegue il solo recupero dei passaggi e specifica quali canali li hanno
# trovati.
import time
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..dependencies.database import get_session
from ..dependencies.retrieval import get_retrieval_service
from ..models.retrieval import RetrievalMode, RetrievalRequest, RetrievalResponse
from ..repositories.agent_settings import get_agent_settings
from ..services.retrieval import RetrievalService

router = APIRouter()


@router.post(
    "",
    tags=["retrieval"],
    response_model=RetrievalResponse,
)
def retrieval(
    request: RetrievalRequest,
    retrieval_service: Annotated[RetrievalService, Depends(get_retrieval_service)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RetrievalResponse:
    start = time.perf_counter()
    mode = get_agent_settings(session).retrieval_mode
    hybrid = mode == RetrievalMode.HYBRID

    result = retrieval_service.retrieve_mode(
        query=request.query,
        mode=mode,
        top_k=request.top_k,
        rerank=request.rerank,
        lexical=hybrid and settings.retrieval_lexical,
        rerank_after_fusion=hybrid and settings.retrieval_rerank_after_fusion,
    )

    processing_time_ms = (time.perf_counter() - start) * 1000

    return RetrievalResponse(
        query=request.query,
        chunks=result.chunks,
        total=len(result.chunks),
        processing_time_ms=processing_time_ms,
        retrieval_mode=mode,
        effective_mode=result.effective_mode,
        graph_status=result.graph_status,
        channels=result.channels,
    )

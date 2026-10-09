from fastapi import APIRouter, Depends
from ..dependencies.retrieval import get_retrieval_service
from ..services.retrieval import RetrievalService
from ..models.retrieval import RetrievalRequest, RetrievalResponse
import time

router = APIRouter()


@router.post(
    "",
    tags=["retrieval"],
    response_model=RetrievalResponse,
)
def retrieval(
    request: RetrievalRequest,
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
) -> RetrievalResponse:
    start = time.perf_counter()

    chunks = retrieval_service.retrieve(
        query=request.query,
        top_k=request.top_k,
    )

    processing_time_ms = (time.perf_counter() - start) * 1000

    return RetrievalResponse(
        query=request.query,
        chunks=chunks,
        total=len(chunks),
        processing_time_ms=processing_time_ms,
    )

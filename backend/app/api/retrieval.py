from fastapi import APIRouter, Depends
from ..dependencies.retrieval import get_retrieval_service
from ..services.retrieval import RetrievalService
from ..models.retrieval import RetrievalRequest
from ..models.document import DocumentRetrievedChunks

router = APIRouter()


@router.post(
    "",
    tags=["retrieval"],
    response_model=DocumentRetrievedChunks,
)
def retrieval(
    request: RetrievalRequest,
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
):
    return retrieval_service.retrieve(
        query=request.query,
        top_k=request.top_k,
    )

# Le rotte documentali espongono i metadati, il PDF originale e il caricamento immediato.
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from ..dependencies.document import (
    get_document_service,
    get_scoped_document_repository,
)
from ..models.document import (
    DocumentBulkUploadResult,
    DocumentGetResponse,
    DocumentSummary,
    DocumentUploadResult,
)
from ..pdf_upload import MAX_BATCH_FILES
from ..repositories.document.repository import DocumentRepository
from ..services.document import DocumentService
from .document_upload import (
    NDJSON,
    BulkUploadRoute,
    bulk_upload_response,
    process_upload,
)

router = APIRouter()
bulk_router = APIRouter(route_class=BulkUploadRoute)
ScopedDocumentRepository = Annotated[
    DocumentRepository, Depends(get_scoped_document_repository)
]


@router.get("", tags=["documents"], response_model=list[DocumentSummary])
async def list_documents(
    document_repository: ScopedDocumentRepository,
) -> list[DocumentSummary]:
    return await run_in_threadpool(document_repository.list_documents)


@router.get(
    "/{document_id}", tags=["documents"], response_model=DocumentGetResponse | None
)
async def get_document(
    document_id: UUID,
    document_repository: ScopedDocumentRepository,
) -> DocumentGetResponse | None:
    document = await run_in_threadpool(document_repository.get, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="file not found",
        )

    return DocumentGetResponse(
        id=document.id,
        uploaded_at=document.uploaded_at,
        filename=document.name,
        collection_id=document.collection_id,
    )


@router.get("/{document_id}/file", tags=["documents"])
async def get_file(
    document_id: UUID,
    document_repository: ScopedDocumentRepository,
) -> Response:
    document = await run_in_threadpool(document_repository.get, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="file not found",
        )

    return Response(
        content=document.content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{document.name.replace(chr(34), "").replace(chr(13), "").replace(chr(10), "")}"'
        },
    )


@router.post("", tags=["documents"], response_model=DocumentUploadResult)
async def upload_document(
    file: UploadFile = File(...),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentUploadResult:
    return await process_upload(file, document_service)


@bulk_router.post(
    "/bulk",
    tags=["documents"],
    response_model=list[DocumentBulkUploadResult],
    responses={
        200: {"content": {NDJSON: {"schema": {"type": "string"}}}},
        413: {"description": "Bulk upload too large"},
    },
)
async def upload_documents_bulk(
    request: Request,
    response: Response,
    files: Annotated[list[UploadFile], File(min_length=1, max_length=MAX_BATCH_FILES)],
    document_service: DocumentService = Depends(get_document_service),
) -> list[DocumentBulkUploadResult] | StreamingResponse:
    return await bulk_upload_response(request, response, files, document_service)


router.include_router(bulk_router)


@router.delete("/{document_id}", tags=["documents"], response_model=bool | None)
async def delete_document(
    document_id: UUID,
    document_repository: ScopedDocumentRepository,
) -> bool | None:
    return await run_in_threadpool(document_repository.delete, document_id)

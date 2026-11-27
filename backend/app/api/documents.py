import logging
from collections.abc import AsyncIterator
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
from fastapi.routing import APIRoute

from ..dependencies.document import (
    get_document_service,
    get_scoped_document_repository,
)
from ..errors import InvalidDocumentError
from ..models.document import (
    DocumentBulkUploadResult,
    DocumentGetResponse,
    DocumentSummary,
    DocumentUploadResult,
)
from ..repositories.document.repository import DocumentRepository
from ..services.document import DocumentService

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_BULK_FILES = 10
MAX_BULK_FILE_BYTES = 50 * 1024 * 1024
MAX_BULK_BODY_BYTES = MAX_BULK_FILE_BYTES + 1024 * 1024  # Includes multipart overhead.
NDJSON = "application/x-ndjson"


class BulkUploadRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def limit_upload(request: Request) -> Response:
            received_bytes = 0

            async def receive():
                nonlocal received_bytes
                message = await request.receive()
                received_bytes += len(message.get("body", b""))
                if received_bytes > MAX_BULK_BODY_BYTES:
                    raise HTTPException(
                        status_code=413, detail="Bulk upload body is too large."
                    )
                return message

            return await handler(Request(request.scope, receive))

        return limit_upload


bulk_router = APIRouter(route_class=BulkUploadRoute)
DocumentReader = Annotated[DocumentRepository, Depends(get_scoped_document_repository)]


@router.get("", tags=["documents"], response_model=list[DocumentSummary])
async def list_documents(
    document_repository: DocumentReader,
) -> list[DocumentSummary]:
    return await run_in_threadpool(document_repository.list_documents)


@router.get(
    "/{document_id}", tags=["documents"], response_model=DocumentGetResponse | None
)
async def get_document(
    document_id: UUID,
    document_repository: DocumentReader,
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
    document_repository: DocumentReader,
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
    return await _process_upload(file, document_service)


async def _process_upload(
    file: UploadFile, document_service: DocumentService
) -> DocumentUploadResult:
    document = await document_service.to_domain_document(file)
    if document is None:
        raise HTTPException(status_code=400, detail="file not valid")

    return await run_in_threadpool(document_service.insert, document)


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
    files: Annotated[list[UploadFile], File(min_length=1, max_length=MAX_BULK_FILES)],
    document_service: DocumentService = Depends(get_document_service),
) -> list[DocumentBulkUploadResult] | StreamingResponse:
    if sum(file.size or 0 for file in files) > MAX_BULK_FILE_BYTES:
        raise HTTPException(
            status_code=413, detail="PDF files exceed the 50 MiB batch limit."
        )

    results = _bulk_results(files, document_service)
    if request.headers.get("accept") == NDJSON:
        return StreamingResponse(
            (result.model_dump_json() + "\n" async for result in results),
            media_type=NDJSON,
            headers={
                "Vary": "Accept",
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            },
        )
    response.headers["Vary"] = "Accept"
    return [result async for result in results]


async def _bulk_results(
    files: list[UploadFile], document_service: DocumentService
) -> AsyncIterator[DocumentBulkUploadResult]:
    for file in files:
        filename = file.filename or ""
        try:
            document = await _process_upload(file, document_service)
        except InvalidDocumentError as exc:
            yield DocumentBulkUploadResult(filename=filename, error=str(exc))
        except Exception:
            logger.exception("Failed to process a PDF in a bulk upload")
            yield DocumentBulkUploadResult(
                filename=filename, error="Could not process PDF."
            )
        else:
            yield DocumentBulkUploadResult(filename=filename, document=document)


router.include_router(bulk_router)


@router.delete("/{document_id}", tags=["documents"], response_model=bool | None)
async def delete_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> bool | None:
    return await run_in_threadpool(document_service.delete, document_id)

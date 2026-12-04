# Le rotte di caricamento condividono i limiti sulla richiesta e restituiscono l'esito
# di ciascun PDF.
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute

from .. import pdf_upload
from ..errors import InvalidDocumentError
from ..models.document import DocumentBulkUploadResult, DocumentUploadResult

if TYPE_CHECKING:
    from ..services.document import DocumentService

logger = logging.getLogger(__name__)
NDJSON = "application/x-ndjson"


class BulkUploadRoute(APIRoute):
    body_limit_detail = "Bulk upload body is too large."

    def get_route_handler(self):
        handler = super().get_route_handler()

        # Conta i byte in arrivo prima che il parser multipart consumi l'intera richiesta.
        async def limit_upload(request: Request) -> Response:
            received_bytes = 0

            async def receive():
                nonlocal received_bytes
                message = await request.receive()
                received_bytes += len(message.get("body", b""))
                if received_bytes > pdf_upload.MAX_BODY_BYTES:
                    raise HTTPException(413, self.body_limit_detail)
                return message

            return await handler(Request(request.scope, receive))

        return limit_upload


def require_batch_size(size: int) -> None:
    if size > pdf_upload.MAX_BATCH_BYTES:
        raise HTTPException(413, "PDF files exceed the 50 MiB batch limit.")


async def process_upload(
    file: UploadFile, service: DocumentService, *, collection_id: UUID | None = None
) -> DocumentUploadResult:
    document = await service.to_domain_document(file)
    if document is None:
        raise HTTPException(status_code=400, detail="file not valid")
    if collection_id is not None:
        document = document.model_copy(update={"collection_id": collection_id})
    return await run_in_threadpool(service.insert, document)


async def _bulk_results(
    files: list[UploadFile], service: DocumentService, *, collection_id: UUID | None
) -> AsyncIterator[DocumentBulkUploadResult]:
    for file in files:
        filename = file.filename or ""
        try:
            document = await process_upload(file, service, collection_id=collection_id)
        except InvalidDocumentError as exc:
            yield DocumentBulkUploadResult(filename=filename, error=str(exc))
        except Exception:
            logger.exception("Failed to process a PDF in a bulk upload")
            yield DocumentBulkUploadResult(
                filename=filename, error="Could not process PDF."
            )
        else:
            yield DocumentBulkUploadResult(filename=filename, document=document)


async def bulk_upload_response(
    request: Request,
    response: Response,
    files: list[UploadFile],
    service: DocumentService,
    *,
    collection_id: UUID | None = None,
) -> list[DocumentBulkUploadResult] | StreamingResponse:
    require_batch_size(sum(file.size or 0 for file in files))
    results = _bulk_results(files, service, collection_id=collection_id)
    # Il client NDJSON può aggiornare l'avanzamento man mano che termina ciascun file.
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

# L'API registra i PDF in coda e restituisce lo stato dei job, mentre l'indicizzazione è
# affidata al worker.
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from .. import pdf_upload
from ..dependencies.ingestion import get_ingestion_repository
from ..errors import DocumentTooLargeError, InvalidDocumentError
from ..models.ingestion import IngestionAcceptedItem, IngestionBatchResult, IngestionJob
from ..repositories.ingestion import (
    IngestionCapacity,
    IngestionConflict,
    IngestionRepository,
)
from .document_upload import BulkUploadRoute, require_batch_size


class IngestionUploadRoute(BulkUploadRoute):
    body_limit_detail = "Upload body exceeds the 50 MiB batch limit."


router = APIRouter(
    prefix="/ingestion/jobs", tags=["ingestion"], route_class=IngestionUploadRoute
)


async def _call(method, *args, **kwargs):
    try:
        return await run_in_threadpool(method, *args, **kwargs)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except IngestionCapacity as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": "10"}) from exc
    except IngestionConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post(
    "",
    status_code=202,
    response_model=IngestionBatchResult,
    operation_id="enqueue_ingestion_jobs",
)
async def enqueue_ingestion_jobs(
    files: Annotated[
        list[UploadFile], File(min_length=1, max_length=pdf_upload.MAX_BATCH_FILES)
    ],
    idempotency_keys: Annotated[
        list[UUID], Form(min_length=1, max_length=pdf_upload.MAX_BATCH_FILES)
    ],
    collection_id: UUID | None = None,
    repository: IngestionRepository = Depends(get_ingestion_repository),
) -> IngestionBatchResult:
    if len(files) != len(idempotency_keys) or len(set(idempotency_keys)) != len(
        idempotency_keys
    ):
        raise HTTPException(422, "Provide one distinct idempotency key for each file.")
    require_batch_size(sum(file.size or 0 for file in files))
    # Controlla il peso di tutto il lotto prima di creare il primo job persistente.
    prepared = []
    total = 0
    for file in files:
        content = await file.read(pdf_upload.MAX_DOCUMENT_BYTES + 1)
        total += len(content)
        require_batch_size(total)
        prepared.append((file.filename or "", content))
    items = []
    # La chiave appartiene al singolo PDF, così il client può ripetere una richiesta
    # senza duplicarlo.
    for (filename, content), key in zip(prepared, idempotency_keys, strict=True):
        try:
            pdf_upload.validate_pdf_content(content)
            pdf_upload.validate_pdf_filename(filename)
        except DocumentTooLargeError as exc:
            items.append(
                IngestionAcceptedItem(
                    filename=filename,
                    error_code="file_too_large",
                    error=str(exc),
                )
            )
            continue
        except InvalidDocumentError:
            items.append(
                IngestionAcceptedItem(
                    filename=filename,
                    error_code="invalid_pdf",
                    error="Only PDF files with a valid PDF signature are supported.",
                )
            )
            continue
        try:
            job = await _call(
                repository.enqueue,
                filename=filename,
                content=content,
                idempotency_key=key,
                collection_id=collection_id,
            )
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            items.append(
                IngestionAcceptedItem(
                    filename=filename,
                    error_code="idempotency_conflict",
                    error=exc.detail,
                )
            )
        else:
            items.append(IngestionAcceptedItem(filename=filename, job=job))
    return IngestionBatchResult(items=items)


@router.get("", response_model=list[IngestionJob], operation_id="list_ingestion_jobs")
async def list_ingestion_jobs(
    collection_id: UUID | None = None,
    repository: IngestionRepository = Depends(get_ingestion_repository),
) -> list[IngestionJob]:
    return await _call(repository.list, collection_id)


def _scope(request, collection_id):
    # La presenza del parametro distingue il filtro esplicito dall'assenza di un filtro.
    return (
        {"collection_id": collection_id}
        if "collection_id" in request.query_params
        else {}
    )


@router.get("/{job_id}", response_model=IngestionJob, operation_id="get_ingestion_job")
async def get_ingestion_job(
    job_id: UUID,
    request: Request,
    collection_id: UUID | None = None,
    repository: IngestionRepository = Depends(get_ingestion_repository),
) -> IngestionJob:
    return await _call(repository.get, job_id, **_scope(request, collection_id))


@router.post(
    "/{job_id}/retry", response_model=IngestionJob, operation_id="retry_ingestion_job"
)
async def retry_ingestion_job(
    job_id: UUID,
    request: Request,
    collection_id: UUID | None = None,
    repository: IngestionRepository = Depends(get_ingestion_repository),
) -> IngestionJob:
    return await _call(repository.retry, job_id, **_scope(request, collection_id))


@router.post(
    "/{job_id}/cancel", response_model=IngestionJob, operation_id="cancel_ingestion_job"
)
async def cancel_ingestion_job(
    job_id: UUID,
    request: Request,
    collection_id: UUID | None = None,
    repository: IngestionRepository = Depends(get_ingestion_repository),
) -> IngestionJob:
    return await _call(repository.cancel, job_id, **_scope(request, collection_id))

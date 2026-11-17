from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.routing import APIRoute

from ..dependencies.ingestion import get_ingestion_repository
from ..models.ingestion import IngestionAcceptedItem, IngestionBatchResult, IngestionJob
from ..repositories.ingestion import (
    IngestionCapacity,
    IngestionConflict,
    IngestionRepository,
)

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_BATCH_BYTES = 50 * 1024 * 1024
MAX_BODY_BYTES = MAX_BATCH_BYTES + 1024 * 1024


class IngestionUploadRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > MAX_BODY_BYTES:
                    raise HTTPException(
                        413, "Upload body exceeds the 50 MiB batch limit."
                    )
                return message

            return await handler(Request(request.scope, receive))

        return bounded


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
    files: Annotated[list[UploadFile], File(min_length=1, max_length=10)],
    idempotency_keys: Annotated[list[UUID], Form(min_length=1, max_length=10)],
    collection_id: UUID | None = None,
    repository: IngestionRepository = Depends(get_ingestion_repository),
) -> IngestionBatchResult:
    if len(files) != len(idempotency_keys) or len(set(idempotency_keys)) != len(
        idempotency_keys
    ):
        raise HTTPException(422, "Provide one distinct idempotency key for each file.")
    if sum(file.size or 0 for file in files) > MAX_BATCH_BYTES:
        raise HTTPException(413, "PDF files exceed the 50 MiB batch limit.")
    # Validate/read the entire bounded batch before any durable admission.
    prepared = []
    total = 0
    for file in files:
        content = await file.read(MAX_FILE_BYTES + 1)
        total += len(content)
        if total > MAX_BATCH_BYTES:
            raise HTTPException(413, "PDF files exceed the 50 MiB batch limit.")
        prepared.append((file.filename or "", content))
    items = []
    for (filename, content), key in zip(prepared, idempotency_keys, strict=True):
        if len(content) > MAX_FILE_BYTES:
            items.append(
                IngestionAcceptedItem(
                    filename=filename,
                    error_code="file_too_large",
                    error="PDF exceeds the 20 MiB upload limit.",
                )
            )
            continue
        if (
            not filename
            or not filename.lower().endswith(".pdf")
            or not content.startswith(b"%PDF-")
        ):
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

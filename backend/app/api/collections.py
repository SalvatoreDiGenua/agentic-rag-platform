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

from ..dependencies.collection import get_collection_service
from ..dependencies.document import get_document_service
from ..models.collection import Collection, CollectionCreate, CollectionUpdate
from ..models.document import DocumentBulkUploadResult, DocumentSummary
from ..models.ontology import OntologyProposal, OntologySchema
from ..services.collection import CollectionService
from ..services.document import DocumentService
from .documents import (
    MAX_BULK_FILE_BYTES,
    MAX_BULK_FILES,
    NDJSON,
    BulkUploadRoute,
    _bulk_results,
)

router = APIRouter(tags=["collections"])
bulk_router = APIRouter(route_class=BulkUploadRoute)
CollectionServiceDep = Annotated[CollectionService, Depends(get_collection_service)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]


def invoke(call, *args):
    try:
        return call(*args)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=list[Collection])
def list_collections(service: CollectionServiceDep):
    return service.list()


@router.post("", response_model=Collection, status_code=201)
def create_collection(payload: CollectionCreate, service: CollectionServiceDep):
    return service.create(payload)


@router.get("/{collection_id}", response_model=Collection)
def get_collection(collection_id: UUID, service: CollectionServiceDep):
    return invoke(service.get, collection_id)


@router.patch("/{collection_id}", response_model=Collection)
def update_collection(
    collection_id: UUID, payload: CollectionUpdate, service: CollectionServiceDep
):
    return invoke(service.update, collection_id, payload)


@router.delete("/{collection_id}", response_model=bool)
def delete_collection(collection_id: UUID, service: CollectionServiceDep):
    return invoke(service.delete, collection_id)


@router.get("/{collection_id}/documents", response_model=list[DocumentSummary])
def list_documents(collection_id: UUID, service: CollectionServiceDep):
    return invoke(service.documents, collection_id)


class ScopedUploadService:
    def __init__(self, service: DocumentService, collection_id: UUID):
        self.service = service
        self.collection_id = collection_id

    async def to_domain_document(self, file):
        document = await self.service.to_domain_document(file)
        return (
            document.model_copy(update={"collection_id": self.collection_id})
            if document
            else None
        )

    def insert(self, document):
        return self.service.insert(document)


@bulk_router.post(
    "/{collection_id}/documents",
    response_model=list[DocumentBulkUploadResult],
    responses={200: {"content": {NDJSON: {"schema": {"type": "string"}}}}},
)
async def upload_documents(
    collection_id: UUID,
    request: Request,
    response: Response,
    files: Annotated[list[UploadFile], File(min_length=1, max_length=MAX_BULK_FILES)],
    document_service: DocumentServiceDep,
    service: CollectionServiceDep,
):
    await run_in_threadpool(invoke, service.get, collection_id)
    if sum(file.size or 0 for file in files) > MAX_BULK_FILE_BYTES:
        raise HTTPException(
            status_code=413, detail="PDF files exceed the 50 MiB batch limit."
        )
    results = _bulk_results(files, ScopedUploadService(document_service, collection_id))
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


router.include_router(bulk_router)


@router.post(
    "/{collection_id}/metadata/regenerate", response_model=Collection, status_code=202
)
def regenerate_metadata(collection_id: UUID, service: CollectionServiceDep):
    try:
        return service.queue_metadata(collection_id, explicit=True)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{collection_id}/ontologies", response_model=list[OntologyProposal])
def list_ontologies(collection_id: UUID, service: CollectionServiceDep):
    return invoke(service.ontologies, collection_id)


@router.post(
    "/{collection_id}/ontologies/propose", response_model=Collection, status_code=202
)
def propose_ontology(collection_id: UUID, service: CollectionServiceDep):
    return invoke(service.queue_ontology, collection_id)


@router.patch(
    "/{collection_id}/ontologies/{ontology_id}", response_model=OntologyProposal
)
def edit_ontology(
    collection_id: UUID,
    ontology_id: UUID,
    payload: OntologySchema,
    service: CollectionServiceDep,
):
    return invoke(service.edit_ontology, collection_id, ontology_id, payload)


@router.post(
    "/{collection_id}/ontologies/{ontology_id}/approve", response_model=Collection
)
def approve_ontology(
    collection_id: UUID, ontology_id: UUID, service: CollectionServiceDep
):
    return invoke(service.approve, collection_id, ontology_id)


@router.post(
    "/{collection_id}/ontologies/{ontology_id}/reject", response_model=Collection
)
def reject_ontology(
    collection_id: UUID, ontology_id: UUID, service: CollectionServiceDep
):
    return invoke(service.reject, collection_id, ontology_id)


@router.post("/{collection_id}/reindex", response_model=Collection, status_code=202)
def reindex_collection(collection_id: UUID, service: CollectionServiceDep):
    return invoke(service.queue_reindex, collection_id)

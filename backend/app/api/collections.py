# Le raccolte delimitano i documenti consultabili e hanno un proprio ciclo di
# generazione e approvazione dell'ontologia.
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

from ..dependencies.collection import get_collection_service
from ..dependencies.document import get_document_service
from ..knowledge_graph.ontology_validation import OntologyValidationUnavailable
from ..models.collection import Collection, CollectionCreate, CollectionUpdate
from ..models.document import DocumentBulkUploadResult, DocumentSummary
from ..models.ontology import OntologyProposal, OntologySchema
from ..pdf_upload import MAX_BATCH_FILES
from ..services.collection import CollectionService
from ..services.document import DocumentService
from .document_upload import NDJSON, BulkUploadRoute, bulk_upload_response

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


@bulk_router.post(
    "/{collection_id}/documents",
    response_model=list[DocumentBulkUploadResult],
    responses={200: {"content": {NDJSON: {"schema": {"type": "string"}}}}},
)
async def upload_documents(
    collection_id: UUID,
    request: Request,
    response: Response,
    files: Annotated[list[UploadFile], File(min_length=1, max_length=MAX_BATCH_FILES)],
    document_service: DocumentServiceDep,
    service: CollectionServiceDep,
):
    # Verifica l'esistenza della raccolta prima di iniziare a processare o trasmettere il lotto.
    await run_in_threadpool(invoke, service.get, collection_id)
    return await bulk_upload_response(
        request, response, files, document_service, collection_id=collection_id
    )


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
    try:
        return invoke(service.approve, collection_id, ontology_id)
    except OntologyValidationUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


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

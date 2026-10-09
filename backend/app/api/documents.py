from uuid import UUID
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from ..services.document import DocumentService
from ..models.document import Document, DocumentUploadResult
from ..dependencies.document import get_document_service

router = APIRouter()


@router.get("/{document_id}", tags=["documents"], response_model=Document | None)
async def get_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> Document | None:
    return document_service.get(document_id)


@router.post("", tags=["documents"], response_model=DocumentUploadResult)
async def upload_document(
    document: UploadFile = File(...),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentUploadResult:
    name = document.filename
    if name is None or name == "":
        raise HTTPException(status_code=400, detail="file doesn't have a name")

    content = await document.read()
    return document_service.insert(
        Document(id=None, name=name, content=content, uploaded_at=None)
    )


@router.delete("/{document_id}", tags=["documents"], response_model=bool | None)
async def delete_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> bool | None:
    return document_service.delete(document_id)

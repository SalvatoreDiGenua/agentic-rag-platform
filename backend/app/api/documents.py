from uuid import UUID
from fastapi import APIRouter, Depends, Response, UploadFile, File, HTTPException
from ..services.document import DocumentService
from ..models.document import Document, DocumentGetResponse, DocumentUploadResult
from ..dependencies.document import get_document_service

router = APIRouter()


@router.get(
    "/{document_id}", tags=["documents"], response_model=DocumentGetResponse | None
)
async def get_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentGetResponse | None:
    document = document_service.get(document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="file not found",
        )

    return DocumentGetResponse(
        id=document.id, uploaded_at=document.uploaded_at, filename=document.name
    )


@router.get("/{document_id}/file", tags=["documents"])
async def get_file(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> Response:
    document = document_service.get(document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="file not found",
        )

    return Response(
        content=document.content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{document.name}"'},
    )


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
        Document(name=name, content=content, uploaded_at=None)
    )


@router.delete("/{document_id}", tags=["documents"], response_model=bool | None)
async def delete_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> bool | None:
    return document_service.delete(document_id)

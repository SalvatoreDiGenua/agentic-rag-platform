from uuid import UUID
from fastapi import APIRouter, Depends, Response, UploadFile, File, HTTPException
from fastapi.concurrency import run_in_threadpool
from ..services.document import DocumentService
from ..models.document import Document, DocumentGetResponse, DocumentUploadResult, DocumentSummary
from ..dependencies.document import get_document_service

router = APIRouter()


@router.get("", tags=["documents"], response_model=list[DocumentSummary])
async def list_documents(
    document_service: DocumentService = Depends(get_document_service),
) -> list[DocumentSummary]:
    return await run_in_threadpool(document_service.list)


@router.get(
    "/{document_id}", tags=["documents"], response_model=DocumentGetResponse | None
)
async def get_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentGetResponse | None:
    document = await run_in_threadpool(document_service.get, document_id)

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
    document = await run_in_threadpool(document_service.get, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="file not found",
        )

    return Response(
        content=document.content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{document.name.replace(chr(34), "").replace(chr(13), "").replace(chr(10), "")}"'},
    )


@router.post("", tags=["documents"], response_model=DocumentUploadResult)
async def upload_document(
    file: UploadFile = File(...),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentUploadResult:
    document = await document_service.to_domain_document(file)
    if document is None:
        raise HTTPException(status_code=400, detail="file not valid")

    return await run_in_threadpool(
        document_service.insert,
        Document(name=document.name, content=document.content, uploaded_at=None),
    )


@router.delete("/{document_id}", tags=["documents"], response_model=bool | None)
async def delete_document(
    document_id: UUID,
    document_service: DocumentService = Depends(get_document_service),
) -> bool | None:
    return await run_in_threadpool(document_service.delete, document_id)

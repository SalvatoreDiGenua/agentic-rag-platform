from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from ..services.document import DocumentService
from ..models.document import Document
from datetime import datetime, timezone

router = APIRouter()


@router.post("", tags=["documents"])
async def upload_document(
    document: UploadFile = File(...), document_service=Depends(DocumentService)
):
    name = document.filename
    if name is None or name == "":
        raise HTTPException(status_code=400, detail="file doesn't have a name")

    content = await document.read()
    uploaded_at = datetime.now(timezone.utc)

    return document_service.process_document(
        Document(name=name, content=content, uploaded_at=uploaded_at)
    )

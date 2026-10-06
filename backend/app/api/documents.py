from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from ..services.document import DocumentService
from ..models.document import Document, DocumentUploadResult
from datetime import datetime, timezone
from ..dependencies.documents import get_document_service
import uuid

router = APIRouter()


@router.post("", tags=["documents"], response_model=DocumentUploadResult)
async def upload_document(
    document: UploadFile = File(...),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentUploadResult:
    name = document.filename
    if name is None or name == "":
        raise HTTPException(status_code=400, detail="file doesn't have a name")

    content = await document.read()
    uploaded_at = datetime.now(timezone.utc)
    id: str = str(uuid.uuid4())

    return document_service.process_document(
        Document(id=id, name=name, content=content, uploaded_at=uploaded_at)
    )

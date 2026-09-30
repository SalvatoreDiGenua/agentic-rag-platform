from fastapi import Depends
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractor


def get_document_service(
    pdf_extractor: PdfExtractor = Depends(PdfExtractor),
) -> DocumentService:
    return DocumentService(pdf_extractor)

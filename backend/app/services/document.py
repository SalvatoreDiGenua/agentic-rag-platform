from fastapi import Depends
from ..models.document import Document
from .pdf_extractor import PdfExtractor


class DocumentService:

    def __init__(self, pdf_extractor: PdfExtractor = Depends(PdfExtractor)):
        self.pdf_extractor = pdf_extractor

    def process_document(self, document: Document) -> str:
        return self.pdf_extractor.extract(document.content)

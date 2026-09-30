from ..models.document import Document, DocumentPage
from .pdf_extractor import PdfExtractor


class DocumentService:

    def __init__(self, pdf_extractor: PdfExtractor):
        self.pdf_extractor = pdf_extractor

    def process_document(self, document: Document) -> list[DocumentPage]:
        return self.pdf_extractor.extract(document)

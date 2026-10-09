from uuid import uuid4
from pypdf import PdfReader
from io import BytesIO
from ..models.document import Document, DocumentPage, DocumentPages


class PdfExtractorService:
    def extract(self, document: Document) -> DocumentPages:
        stream = BytesIO(document.content)
        reader = PdfReader(stream=stream)
        document_pages: DocumentPages = []
        for page_number, page in enumerate(reader.pages, start=1):
            text_extracted = page.extract_text()
            document_pages.append(
                DocumentPage(
                    id=uuid4(),
                    document_id=document.id,
                    page_number=page_number,
                    text=text_extracted,
                )
            )

        return document_pages

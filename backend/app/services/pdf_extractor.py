from pypdf import PdfReader
from io import BytesIO
from ..models.document import Document, DocumentPage


class PdfExtractor:
    def extract(self, document: Document) -> list[DocumentPage]:
        stream = BytesIO(document.content)
        reader = PdfReader(stream=stream)
        document_pages: list[DocumentPage] = []
        for page_number, page in enumerate(reader.pages, start=1):
            text_extracted = page.extract_text()
            document_pages.append(
                DocumentPage(
                    page_number=page_number,
                    text=text_extracted,
                    document_name=document.name,
                )
            )

        return document_pages

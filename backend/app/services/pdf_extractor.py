from pypdf import PdfReader
from io import BytesIO
from ..models.document import Document, DocumentPage, DocumentPages
from ..errors import InvalidDocumentError


class PdfExtractorService:
    def extract(self, document: Document) -> DocumentPages:
        try:
            reader = PdfReader(BytesIO(document.content))
            pages: DocumentPages = []
            for page_number, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if text:
                    pages.append(
                        DocumentPage(
                            document_id=document.id,
                            page_number=page_number,
                            text=text,
                        )
                    )
        except Exception as exc:
            raise InvalidDocumentError("Could not extract text from PDF.") from exc

        if not pages:
            raise InvalidDocumentError(
                "This PDF has no extractable text; OCR is not supported yet."
            )
        return pages

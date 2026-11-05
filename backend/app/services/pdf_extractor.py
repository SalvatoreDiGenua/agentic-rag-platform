import re
from io import BytesIO

from pypdf import PageObject, PdfReader
from pypdf.errors import PdfReadError

from ..errors import InvalidDocumentError
from ..models.document import Document, DocumentPage, DocumentPages

_COLUMN_GAP = re.compile(r"[ \t]{12,}")


def _extract_page_text(page: PageObject) -> str:
    if "/Contents" not in page:
        return ""
    if page.rotation:
        return page.extract_text() or ""

    try:
        layout = (
            page.extract_text(extraction_mode="layout", layout_mode_strip_rotated=False)
            or ""
        )
    except (IndexError, KeyError, PdfReadError, ValueError):
        return page.extract_text() or ""
    aligned_columns = 0
    for line in layout.splitlines():
        columns = _COLUMN_GAP.split(line.strip())
        if len(columns) == 2 and all(len(column) >= 28 for column in columns):
            aligned_columns += 1
            if aligned_columns >= 3:
                # Layout mode interleaves columns row by row. Use the PDF's
                # text stream order when it provides the better reading order.
                return page.extract_text() or ""
        else:
            aligned_columns = 0
    return layout if layout.strip() else (page.extract_text() or "")


class PdfExtractorService:
    def extract(self, document: Document) -> DocumentPages:
        try:
            reader = PdfReader(BytesIO(document.content))
            pages: DocumentPages = []
            for page_number, page in enumerate(reader.pages, start=1):
                text = _extract_page_text(page).strip()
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

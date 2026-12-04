# L'estrazione prova a preservare l'ordine di lettura del PDF e mantiene la numerazione
# delle pagine originali.

import re
from collections.abc import Callable
from io import BytesIO

from pypdf import PageObject, PdfReader
from pypdf.errors import PdfReadError

from ..errors import DocumentCapacityError, InvalidDocumentError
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
    except (InterruptedError, DocumentCapacityError):
        raise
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
    def extract(
        self,
        document: Document,
        *,
        progress: Callable[[int, int], None] | None = None,
        max_pages: int = 1000,
        max_text_chars: int = 10_000_000,
    ) -> DocumentPages:
        try:
            reader = PdfReader(BytesIO(document.content))
            total = len(reader.pages)
            if total > max_pages:
                raise DocumentCapacityError("PDF exceeds the physical page limit.")
            pages: DocumentPages = []
            text_chars = 0
            for page_number, page in enumerate(reader.pages, start=1):
                text = _extract_page_text(page).strip()
                text_chars += len(text)
                if text_chars > max_text_chars:
                    raise DocumentCapacityError("PDF exceeds the extracted text limit.")
                if text:
                    pages.append(
                        DocumentPage(
                            document_id=document.id,
                            page_number=page_number,
                            text=text,
                        )
                    )
                if progress is not None:
                    progress(page_number, total)
        except (InterruptedError, DocumentCapacityError):
            raise
        except Exception as exc:
            raise InvalidDocumentError("Could not extract text from PDF.") from exc

        if not pages:
            raise InvalidDocumentError(
                "This PDF has no extractable text; OCR is not supported yet."
            )
        return pages

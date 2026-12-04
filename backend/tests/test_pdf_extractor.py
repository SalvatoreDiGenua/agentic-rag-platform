# Le pagine fisiche contano per il progresso anche se sono bianche. Superamento dei
# limiti e annullamento devono propagarsi attraverso il fallback di layout.

from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.document import Document
from app.services.pdf_extractor import PdfExtractorService


def document():
    return Document(id=uuid4(), name="x.pdf", content=b"%PDF-fixture", uploaded_at=None)


def test_progress_counts_blank_physical_pages():
    progress = []
    with (
        patch("app.services.pdf_extractor.PdfReader") as reader,
        patch(
            "app.services.pdf_extractor._extract_page_text", side_effect=["", "Text"]
        ),
    ):
        reader.return_value.pages = [object(), object()]
        pages = PdfExtractorService().extract(
            document(), progress=lambda *p: progress.append(p)
        )
    assert progress == [(1, 2), (2, 2)]
    assert [p.page_number for p in pages] == [2]


def test_capacity_rejected_before_extracting_pages():
    from app.errors import DocumentCapacityError

    with (
        patch("app.services.pdf_extractor.PdfReader") as reader,
        patch("app.services.pdf_extractor._extract_page_text") as extract,
    ):
        reader.return_value.pages = [object(), object()]
        with pytest.raises(DocumentCapacityError):
            PdfExtractorService().extract(document(), max_pages=1)
        extract.assert_not_called()


def test_aggregate_text_capacity_and_cancellation_propagate():
    from app.errors import DocumentCapacityError

    with (
        patch("app.services.pdf_extractor.PdfReader") as reader,
        patch("app.services.pdf_extractor._extract_page_text", return_value="Text"),
    ):
        reader.return_value.pages = [object(), object()]
        with pytest.raises(DocumentCapacityError):
            PdfExtractorService().extract(document(), max_text_chars=7)
        with pytest.raises(InterruptedError):
            PdfExtractorService().extract(
                document(),
                progress=lambda *_: (_ for _ in ()).throw(InterruptedError()),
            )


def test_layout_fallback_does_not_swallow_capacity_control():
    from unittest.mock import Mock

    from app.errors import DocumentCapacityError
    from app.services.pdf_extractor import _extract_page_text

    page = Mock(rotation=0)
    page.__contains__ = Mock(return_value=True)
    page.extract_text.side_effect = [DocumentCapacityError("capacity"), "fallback"]
    with pytest.raises(DocumentCapacityError):
        _extract_page_text(page)

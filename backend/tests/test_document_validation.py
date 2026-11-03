import asyncio
from io import BytesIO

import pytest
from fastapi import UploadFile
from pypdf import PdfWriter

from app.errors import InvalidDocumentError, DocumentTooLargeError
from app.services.document import DocumentService, MAX_DOCUMENT_BYTES
from app.services.pdf_extractor import PdfExtractorService
from app.models.document import Document


def uploaded(name: str, content: bytes) -> UploadFile:
    return UploadFile(file=BytesIO(content), filename=name)


def convert(file: UploadFile):
    # The upload validation does not depend on the database or model services.
    return asyncio.run(DocumentService.to_domain_document(None, file))


def test_pdf_upload_requires_extension_and_magic_bytes():
    with pytest.raises(InvalidDocumentError):
        convert(uploaded("example.txt", b"%PDF-1.7 hello"))
    with pytest.raises(InvalidDocumentError):
        convert(uploaded("example.pdf", b"not a PDF"))
    document = convert(uploaded("example.pdf", b"%PDF-1.7 valid header"))
    assert document.name == "example.pdf"


def test_pdf_upload_has_bounded_read():
    with pytest.raises(DocumentTooLargeError):
        convert(uploaded("big.pdf", b"%PDF-" + b"x" * MAX_DOCUMENT_BYTES))


def test_blank_pdf_needs_ocr_and_is_not_ingested_as_text():
    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(stream)
    with pytest.raises(InvalidDocumentError, match="no extractable text"):
        PdfExtractorService().extract(
            Document(name="blank.pdf", content=stream.getvalue(), uploaded_at=None)
        )

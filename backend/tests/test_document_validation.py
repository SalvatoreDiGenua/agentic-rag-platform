# L'ammissione assegna il PDF alla collezione e ne controlla formato e limiti di lettura
# prima di consegnarlo alla pipeline.

import asyncio
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi import UploadFile
from pypdf import PdfWriter

from app.errors import DocumentTooLargeError, InvalidDocumentError
from app.models.document import Document
from app.pdf_upload import MAX_DOCUMENT_BYTES
from app.services.document import DocumentService
from app.services.pdf_extractor import PdfExtractorService


def uploaded(name: str, content: bytes) -> UploadFile:
    return UploadFile(file=BytesIO(content), filename=name)


def convert(file: UploadFile):
    # The upload validation does not depend on the database or model services.
    return asyncio.run(DocumentService(None, None, None).to_domain_document(file))


def test_scoped_upload_associates_document_before_indexing():
    collection_id = uuid4()
    service = DocumentService(None, None, None, collection_id=collection_id)
    document = asyncio.run(
        service.to_domain_document(uploaded("manual.pdf", b"%PDF-1.7 header"))
    )
    assert document.collection_id == collection_id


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

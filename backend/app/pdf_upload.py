# I limiti e i controlli preliminari dei PDF sono condivisi tra caricamento immediato e
# accodamento.
from .errors import DocumentTooLargeError, InvalidDocumentError

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
MAX_BATCH_FILES = 10
MAX_BATCH_BYTES = 50 * 1024 * 1024
MAX_BODY_BYTES = MAX_BATCH_BYTES + 1024 * 1024  # Multipart overhead.


def validate_pdf_filename(filename: str | None) -> str:
    if not filename or not filename.lower().endswith(".pdf"):
        raise InvalidDocumentError("Only PDF documents are supported.")
    return filename


def validate_pdf_content(content: bytes) -> None:
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLargeError("PDF exceeds the 20 MiB upload limit.")
    if not content.startswith(b"%PDF-"):
        raise InvalidDocumentError("Invalid PDF file signature.")

class InvalidDocumentError(ValueError):
    """Document is unsupported or cannot be ingested."""


class DocumentTooLargeError(InvalidDocumentError):
    """Uploaded document is larger than the configured limit."""

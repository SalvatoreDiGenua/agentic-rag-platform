# Gli errori di dominio distinguono il rifiuto di un documento dai guasti inattesi
# durante l'indicizzazione.
class InvalidDocumentError(ValueError):
    """Document is unsupported or cannot be ingested."""


class DocumentTooLargeError(InvalidDocumentError):
    """Uploaded document is larger than the configured limit."""


class DocumentCapacityError(InvalidDocumentError):
    """The complete document exceeds a parser/indexing capacity limit."""


class NoIndexableTextError(InvalidDocumentError):
    """The extracted text contains no searchable vector leaves."""

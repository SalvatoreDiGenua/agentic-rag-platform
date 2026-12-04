# Un documento senza vettori validi deve fallire prima del salvataggio, così non rimane
# un PDF che la ricerca non potrebbe restituire.

from unittest.mock import Mock

import pytest

from app.errors import InvalidDocumentError
from app.models.document import Document
from app.services.document import DocumentService


def test_zero_vector_document_never_persists():
    extractor, chunker, repository = Mock(), Mock(), Mock()
    chunker.chunk.return_value = []
    service = DocumentService(extractor, chunker, repository)
    with pytest.raises(InvalidDocumentError, match="searchable"):
        service.insert(Document(name="x.pdf", content=b"%PDF-", uploaded_at=None))
    repository.insert.assert_not_called()

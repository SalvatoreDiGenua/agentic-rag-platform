# La classe espone un metodo chiamato `list`. I test controllano che le annotazioni
# continuino a risolvere il tipo predefinito di Python.

"""Collection method names must not shadow built-in types in annotations."""

from typing import get_type_hints

from app.models.document import DocumentSummary
from app.repositories.collection import CollectionRepository


def test_documents_return_annotation_resolves_to_builtin_list():
    assert (
        get_type_hints(CollectionRepository.documents)["return"]
        == list[DocumentSummary]
    )


def test_samples_return_annotation_resolves_to_builtin_list():
    assert (
        get_type_hints(CollectionRepository.samples)["return"] == list[dict[str, str]]
    )

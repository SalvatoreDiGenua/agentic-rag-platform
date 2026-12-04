# I test ispezionano il SQL compilato per verificare che il filtro di collezione riduca
# i candidati prima del limite e dell'ordinamento per rilevanza.

"""SQL boundary checks: scope must be applied before ranking or UUID lookup."""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.database import conversation  # noqa: F401
from app.knowledge_graph.repository import GraphRepository
from app.repositories.document.postgres import PostgresDocumentRepository


def sql(statement):
    return str(statement.compile(dialect=postgresql.dialect()))


@pytest.mark.parametrize("collection_id", [None, uuid4()])
@pytest.mark.parametrize(
    "method,args",
    [
        ("get", [uuid4()]),
        ("get_document_page", [uuid4()]),
        ("get_document_chunk", [uuid4()]),
        ("get_page_details", [uuid4()]),
        ("get_parent_chunks", [[uuid4()]]),
        ("get_retrieved_chunks", [[uuid4()]]),
        ("list_documents", []),
        ("get_all_vector", []),
    ],
)
def test_every_document_read_filters_collection_in_sql(collection_id, method, args):
    session = MagicMock()
    session.scalar.return_value = None
    session.execute.return_value.mappings.return_value.all.return_value = []
    session.execute.return_value.mappings.return_value.one_or_none.return_value = None
    repository = PostgresDocumentRepository(
        session, collection_id=collection_id, scoped=True
    )
    getattr(repository, method)(*args)
    calls = session.scalar.call_args_list + session.execute.call_args_list
    query = sql(calls[-1].args[0])
    expected = (
        "documents.collection_id IS NULL"
        if collection_id is None
        else "documents.collection_id ="
    )
    assert expected in query
    if method in ("get_document_page", "get_document_chunk"):
        assert "JOIN documents" in query


def test_vector_scope_is_inside_candidate_query_before_limit():
    session = MagicMock()
    session.execute.return_value.mappings.return_value = []
    repository = PostgresDocumentRepository(session, collection_id=uuid4(), scoped=True)
    repository.search([1.0] * 768, 5, 0.5)
    query = sql(session.execute.call_args.args[0])
    assert query.index("documents.collection_id =") < query.index("LIMIT")
    assert "<=>" in query


@pytest.mark.parametrize(
    "method,args",
    [("search", [[1.0] * 768, 5, 0.5]), ("get_all_vector", [])],
)
def test_model_filter_applies_to_vectors_before_ranking(method, args):
    session = MagicMock()
    session.execute.return_value.mappings.return_value.all.return_value = []
    model = "jina-ai/jina-embeddings-v5-text-small"
    repository = PostgresDocumentRepository(session, embedding_model=model)
    getattr(repository, method)(*args)
    statement = session.execute.call_args.args[0]
    query = sql(statement)
    assert "documents.embedding_model =" in query
    assert model in statement.compile().params.values()
    if method == "search":
        assert query.index("documents.embedding_model =") < query.index("LIMIT")


def test_administrative_repository_can_list_all_documents():
    session = MagicMock()
    session.execute.return_value.mappings.return_value.all.return_value = []
    PostgresDocumentRepository(session).list_documents()
    assert "documents.collection_id =" not in sql(session.execute.call_args.args[0])


def test_graph_snapshot_filters_collection_before_candidate_enumeration(monkeypatch):
    session = MagicMock()
    session.execute.return_value = []
    monkeypatch.setattr(GraphRepository, "active_ontology", lambda _: ("1", None))
    repository = GraphRepository(session, collection_id=uuid4(), scoped=True)
    repository.load_corpus(max_bytes=1000)
    session.execute.assert_called_once()
    assert "documents.collection_id =" in sql(session.execute.call_args.args[0])

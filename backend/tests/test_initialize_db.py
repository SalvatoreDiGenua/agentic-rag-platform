# Il bootstrap viene osservato senza un server reale per controllare l'abilitazione di
# pgvector e le dipendenze tra le tabelle registrate.

from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from app.database import initialize_db
from app.database.base import Base


def test_bootstrap_enables_pgvector_and_creates_tables(monkeypatch):
    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    metadata = Mock()
    monkeypatch.setattr(initialize_db, "Base", SimpleNamespace(metadata=metadata))
    monkeypatch.setattr(initialize_db, "get_engine", lambda: engine)
    initialize_db.create_tables()

    statements = [call.args[0] for call in connection.execute.call_args_list]
    assert str(statements[0]) == "CREATE EXTENSION IF NOT EXISTS vector"
    assert statements[1:] == []
    metadata.create_all.assert_called_once_with(bind=connection)


def test_bootstrap_registers_graph_table_with_document_cascade():
    table = Base.metadata.tables["document_knowledge_graphs"]
    assert list(table.primary_key.columns.keys()) == ["document_id"]
    (foreign_key,) = table.foreign_keys
    assert foreign_key.target_fullname == "documents.id"
    assert foreign_key.ondelete == "CASCADE"


def test_bootstrap_registers_collections_and_cascading_scope():
    assert {
        "collections",
        "collection_ontologies",
        "collection_jobs",
    } <= Base.metadata.tables.keys()
    for table_name in ("documents", "conversations"):
        field = Base.metadata.tables[table_name].c.collection_id
        assert field.nullable
        (foreign_key,) = field.foreign_keys
        assert foreign_key.target_fullname == "collections.id"
        assert foreign_key.ondelete == "CASCADE"

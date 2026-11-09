from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app.database import initialize_db
from app.database.base import Base


@pytest.mark.parametrize("needs_upgrade", [True, False])
def test_bootstrap_enables_pgvector_and_creates_tables(monkeypatch, needs_upgrade):
    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    metadata = Mock()
    monkeypatch.setattr(initialize_db, "Base", SimpleNamespace(metadata=metadata))
    monkeypatch.setattr(initialize_db, "get_engine", lambda: engine)
    columns = [{"name": "active_agent"}]
    if not needs_upgrade:
        columns.append({"name": "retrieval_mode"})
    monkeypatch.setattr(
        initialize_db,
        "inspect",
        lambda _: SimpleNamespace(get_columns=lambda _: columns),
    )

    initialize_db.create_tables()

    statements = [call.args[0] for call in connection.execute.call_args_list]
    assert str(statements[0]) == "CREATE EXTENSION IF NOT EXISTS vector"
    assert statements[1:] == (
        [initialize_db.ADD_RETRIEVAL_MODE] if needs_upgrade else []
    )
    metadata.create_all.assert_called_once_with(bind=connection)


def test_bootstrap_registers_graph_table_with_document_cascade():
    table = Base.metadata.tables["document_knowledge_graphs"]
    assert list(table.primary_key.columns.keys()) == ["document_id"]
    (foreign_key,) = table.foreign_keys
    assert foreign_key.target_fullname == "documents.id"
    assert foreign_key.ondelete == "CASCADE"

"""Bootstrap must skip existing tables and create only missing ones."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app.database import initialize_db


def _configure(monkeypatch, table_views: list[set[str]]):
    connection = MagicMock()
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = connection
    metadata = Mock()
    metadata.tables = {"documents": object(), "conversations": object()}
    monkeypatch.setattr(initialize_db, "Base", SimpleNamespace(metadata=metadata))
    monkeypatch.setattr(initialize_db, "get_engine", lambda: engine)

    seen = iter(table_views)
    inspector = Mock()
    inspector.get_table_names.side_effect = lambda schema: list(next(seen))
    monkeypatch.setattr(initialize_db, "inspect", lambda bind: inspector)
    return connection, metadata, inspector


def test_bootstrap_skips_all_existing_tables(monkeypatch):
    connection, metadata, inspector = _configure(
        monkeypatch, [{"documents", "conversations"}, {"documents", "conversations"}]
    )
    initialize_db.create_tables()
    metadata.create_all.assert_not_called()
    assert connection.execute.call_count == 2  # lock + CREATE EXTENSION IF NOT EXISTS
    assert inspector.get_table_names.call_count == 2


def test_bootstrap_creates_missing_tables_only(monkeypatch):
    connection, metadata, _ = _configure(
        monkeypatch, [{"documents"}, {"documents", "conversations"}]
    )
    initialize_db.create_tables()
    metadata.create_all.assert_called_once_with(bind=connection, checkfirst=True)


@pytest.mark.parametrize("has_verification_status", [False, True])
def test_bootstrap_upgrades_existing_conversation_messages(monkeypatch, has_verification_status):
    tables = {"documents", "conversations", "conversation_messages"}
    connection, metadata, inspector = _configure(monkeypatch, [tables, tables])
    metadata.tables["conversation_messages"] = object()
    inspector.get_columns.return_value = [{"name": "content"}]
    if has_verification_status:
        inspector.get_columns.return_value.append({"name": "verification_status"})

    initialize_db.create_tables()

    statements = [str(call.args[0]) for call in connection.execute.call_args_list]
    migration = [
        statement for statement in statements
        if "ADD COLUMN IF NOT EXISTS verification_status TEXT" in statement
    ]
    assert len(migration) == (0 if has_verification_status else 1)
    metadata.create_all.assert_not_called()


def test_bootstrap_fails_if_tables_cannot_be_created(monkeypatch):
    _configure(monkeypatch, [{"documents"}, {"documents"}])
    with pytest.raises(RuntimeError, match="missing tables: conversations"):
        initialize_db.create_tables()


def test_bootstrap_rejects_empty_metadata(monkeypatch):
    connection, metadata, _ = _configure(monkeypatch, [])
    metadata.tables = {}
    with pytest.raises(RuntimeError, match="No ORM models"):
        initialize_db.create_tables()
    connection.execute.assert_not_called()

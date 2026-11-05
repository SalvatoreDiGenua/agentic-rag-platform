from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from app.database import initialize_db


def test_bootstrap_enables_pgvector_and_creates_tables(monkeypatch):
    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    metadata = Mock()
    monkeypatch.setattr(initialize_db, "Base", SimpleNamespace(metadata=metadata))
    monkeypatch.setattr(initialize_db, "get_engine", lambda: engine)

    initialize_db.create_tables()

    connection.execute.assert_called_once()
    assert (
        str(connection.execute.call_args.args[0])
        == "CREATE EXTENSION IF NOT EXISTS vector"
    )
    metadata.create_all.assert_called_once_with(bind=connection)

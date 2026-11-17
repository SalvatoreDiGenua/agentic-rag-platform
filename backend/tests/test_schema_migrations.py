import pytest
from alembic.script import ScriptDirectory


def test_migrations_are_packaged_and_render_frozen_baseline_without_database():
    import io

    from alembic import command

    from app.database.migrations import migration_config

    config = migration_config()
    output = io.StringIO()
    config.output_buffer = output
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue()
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "CREATE TABLE document_chunks" in sql
    assert "vector(768)" in sql.lower()
    assert "fk_collection_active_ontology" in sql
    assert ScriptDirectory.from_config(config).get_current_head() == "20261113_baseline"


def test_baseline_downgrade_refuses_to_drop_documents():
    import io

    from alembic import command

    from app.database.migrations import migration_config

    config = migration_config()
    config.output_buffer = io.StringIO()
    with pytest.raises(RuntimeError, match="destructive"):
        command.downgrade(config, "20261113_baseline:base", sql=True)

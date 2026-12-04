# Le migrazioni vengono ispezionate anche senza PostgreSQL per verificare lo schema di
# partenza e impedire rimozioni distruttive in un downgrade.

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
    assert "CREATE INDEX ix_document_chunks_text_fts" in sql
    assert "USING gin (to_tsvector('simple', text)) WHERE embedding IS NOT NULL" in sql
    assert "ALTER TABLE documents ADD COLUMN embedding_model VARCHAR;" in sql
    assert "ALTER TABLE document_graph_work ADD COLUMN extraction_model VARCHAR;" in sql
    assert (
        ScriptDirectory.from_config(config).get_current_head()
        == "20261121_graph_extraction_model"
    )


def test_fts_downgrade_removes_only_the_index():
    import io

    from alembic import command

    from app.database.migrations import migration_config

    config = migration_config()
    config.output_buffer = io.StringIO()
    command.downgrade(config, "20261121_document_fts:20261113_baseline", sql=True)
    sql = config.output_buffer.getvalue()
    assert "DROP INDEX ix_document_chunks_text_fts" in sql
    assert "DROP TABLE" not in sql


def test_baseline_downgrade_refuses_to_drop_documents():
    import io

    from alembic import command

    from app.database.migrations import migration_config

    config = migration_config()
    config.output_buffer = io.StringIO()
    with pytest.raises(RuntimeError, match="destructive"):
        command.downgrade(config, "20261113_baseline:base", sql=True)

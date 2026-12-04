# Le migrazioni vengono provate sia su uno schema vuoto sia su uno storico, dove
# l'adozione deve conservare i dati e rilevare divergenze strutturali.

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.database.base import Base
from app.database.migrations import migration_config, upgrade_schema

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="isolated TEST_DATABASE_URL not set")


@pytest.fixture
def isolated_schema():
    engine = create_engine(URL)
    schema = "adoption_" + uuid4().hex
    with engine.begin() as connection:
        assert (
            connection.scalar(text("select current_database()"))
            == "usability_ingestion_test"
        )
        connection.execute(
            text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        )
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = create_engine(
        URL, connect_args={"options": f"-csearch_path={schema},public"}
    )
    try:
        yield scoped, schema
    finally:
        scoped.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_upgrade_is_idempotent_and_records_revision(isolated_schema):
    engine, _ = isolated_schema
    upgrade_schema(engine)
    upgrade_schema(engine)
    with engine.connect() as connection:
        assert (
            MigrationContext.configure(connection).get_current_revision()
            == "20261121_graph_extraction_model"
        )
        assert set(Base.metadata.tables) <= set(inspect(connection).get_table_names())
        columns = {
            column["name"]
            for column in inspect(connection).get_columns("document_chunks")
        }
        assert {"source_spans", "parent_id", "embedding"} <= columns
        assert "ix_document_chunks_text_fts" in {
            index["name"]
            for index in inspect(connection).get_indexes("document_chunks")
        }

    with engine.begin() as connection:
        command.downgrade(migration_config(connection), "20261113_baseline")
        assert (
            MigrationContext.configure(connection).get_current_revision()
            == "20261113_baseline"
        )
        indexes = {
            index["name"]
            for index in inspect(connection).get_indexes("document_chunks")
        }
        assert "ix_document_chunks_text_fts" not in indexes
        assert "ix_document_chunks_embedding_hnsw" in indexes
    upgrade_schema(engine)


@pytest.fixture
def historical_schema(isolated_schema):
    scoped, _ = isolated_schema
    baseline = (
        Path(__file__).parents[2] / "migrations" / "versions" / "20261113_baseline.json"
    )
    with scoped.begin() as connection:
        for statement in json.loads(baseline.read_text(encoding="utf-8")):
            connection.exec_driver_sql(statement)
    return isolated_schema


def test_existing_schema_requires_adoption_and_preserves_rows(historical_schema):
    scoped, schema = historical_schema
    with scoped.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO agent_settings(singleton,active_agent,retrieval_mode) VALUES (true,'langgraph','vector')"
            )
        )
    with pytest.raises(ValueError, match="stamp-existing"):
        upgrade_schema(scoped)
    upgrade_schema(scoped, stamp_existing=True)
    with scoped.connect() as connection:
        assert connection.scalar(text("SELECT current_schema()")) == schema
        assert (
            MigrationContext.configure(connection).get_current_revision()
            == "20261121_graph_extraction_model"
        )
        assert (
            connection.scalar(
                text("SELECT active_agent FROM agent_settings WHERE singleton")
            )
            == "langgraph"
        )


def test_embedding_model_migration_preserves_existing_vectors(isolated_schema):
    engine, _ = isolated_schema
    with engine.begin() as connection:
        command.upgrade(migration_config(connection), "20261121_document_fts")
        document_id, page_id, chunk_id = uuid4(), uuid4(), uuid4()
        connection.execute(
            text("INSERT INTO documents(id, name, content) VALUES (:id, 'a.pdf', '')"),
            {"id": document_id},
        )
        connection.execute(
            text(
                "INSERT INTO document_pages(id, document_id, page_number, text) "
                "VALUES (:id, :document_id, 1, 'a')"
            ),
            {"id": page_id, "document_id": document_id},
        )
        connection.execute(
            text(
                "INSERT INTO document_chunks(id, page_id, chunk_index, text, embedding) "
                "VALUES (:id, :page_id, 0, 'a', cast(:vector as vector))"
            ),
            {
                "id": chunk_id,
                "page_id": page_id,
                "vector": "[1," + ",".join(["0"] * 767) + "]",
            },
        )

    upgrade_schema(engine)
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT embedding_model FROM documents WHERE id = :id"),
            {"id": document_id},
        ).one() == (None,)
        assert connection.execute(
            text("SELECT vector_dims(embedding) FROM document_chunks WHERE id = :id"),
            {"id": chunk_id},
        ).one() == (768,)


@pytest.mark.parametrize(
    "changes",
    [
        ("ALTER TABLE document_ingestion_jobs DROP CONSTRAINT ck_ingestion_counters",),
        (
            "ALTER TABLE document_ingestion_jobs DROP CONSTRAINT ck_ingestion_counters",
            "ALTER TABLE document_ingestion_jobs ADD CONSTRAINT ck_ingestion_counters CHECK (attempts >= -1)",
        ),
        ("ALTER TABLE agent_settings ADD CHECK (active_agent <> '')",),
        ("ALTER TABLE agent_settings DROP CONSTRAINT agent_settings_pkey",),
        ("DROP TABLE agent_settings",),
        ("ALTER TABLE documents DROP COLUMN name",),
        ("DROP INDEX ix_document_chunks_parent_id",),
        (
            "DROP INDEX uq_collection_ontology_approved",
            (
                "CREATE UNIQUE INDEX uq_collection_ontology_approved "
                "ON collection_ontologies (collection_id)"
            ),
        ),
        ("ALTER TABLE collections DROP CONSTRAINT fk_collection_active_ontology",),
        (
            "ALTER TABLE collection_ontologies DROP CONSTRAINT collection_ontologies_collection_id_fkey",
        ),
    ],
)
def test_historical_schema_rejects_drift(historical_schema, changes):
    scoped, schema = historical_schema
    with scoped.begin() as connection:
        for statement in changes:
            connection.exec_driver_sql(statement)
    with pytest.raises(ValueError, match="differs"):
        upgrade_schema(scoped, stamp_existing=True)
    with scoped.connect() as connection:
        assert connection.scalar(text("SELECT current_schema()")) == schema
        assert MigrationContext.configure(connection).get_current_revision() is None

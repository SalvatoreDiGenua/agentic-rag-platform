import os
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.database.base import Base
from app.database.migrations import upgrade_schema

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
            == "20261113_baseline"
        )
        assert set(Base.metadata.tables) <= set(inspect(connection).get_table_names())
        columns = {
            column["name"]
            for column in inspect(connection).get_columns("document_chunks")
        }
        assert {"source_spans", "parent_id", "embedding"} <= columns


def test_existing_schema_requires_adoption_and_preserves_rows(isolated_schema):
    scoped, schema = isolated_schema
    with scoped.begin() as connection:
        Base.metadata.create_all(
            connection.execution_options(schema_translate_map={None: schema})
        )
        connection.execute(
            text(
                "INSERT INTO agent_settings(singleton,active_agent,retrieval_mode) VALUES (true,'langgraph','vector')"
            )
        )
    with pytest.raises(ValueError, match="stamp-existing"):
        upgrade_schema(scoped)
    upgrade_schema(scoped, stamp_existing=True)
    with scoped.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT active_agent FROM agent_settings WHERE singleton")
            )
            == "langgraph"
        )
    with scoped.begin() as connection:
        connection.execute(text("DELETE FROM alembic_version"))
        connection.execute(
            text(
                "ALTER TABLE document_ingestion_jobs DROP CONSTRAINT ck_ingestion_counters"
            )
        )
    with pytest.raises(ValueError, match="differs"):
        upgrade_schema(scoped, stamp_existing=True)
    with scoped.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE document_ingestion_jobs ADD CONSTRAINT ck_ingestion_counters CHECK (attempts >= -1)"
            )
        )
    with pytest.raises(ValueError, match="differs"):
        upgrade_schema(scoped, stamp_existing=True)
    with scoped.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE document_ingestion_jobs DROP CONSTRAINT ck_ingestion_counters"
            )
        )
        connection.execute(
            text(
                "ALTER TABLE document_ingestion_jobs ADD CONSTRAINT ck_ingestion_counters CHECK (attempts >= 0 AND completed_units >= 0 AND (total_units IS NULL OR total_units >= completed_units))"
            )
        )
    with scoped.begin() as connection:
        connection.execute(
            text("ALTER TABLE agent_settings DROP CONSTRAINT agent_settings_pkey")
        )
    with pytest.raises(ValueError, match="differs"):
        upgrade_schema(scoped, stamp_existing=True)
    with scoped.begin() as connection:
        connection.execute(
            text("ALTER TABLE agent_settings ADD PRIMARY KEY (singleton)")
        )
        connection.execute(text("DROP TABLE agent_settings"))
    with pytest.raises(ValueError, match="differs"):
        upgrade_schema(scoped, stamp_existing=True)
    with scoped.begin() as connection:
        Base.metadata.tables["agent_settings"].create(
            connection.execution_options(schema_translate_map={None: schema})
        )
        connection.execute(text("ALTER TABLE documents DROP COLUMN name"))
        connection.execute(text("DELETE FROM alembic_version"))
    with pytest.raises(ValueError, match="differs"):
        upgrade_schema(scoped, stamp_existing=True)

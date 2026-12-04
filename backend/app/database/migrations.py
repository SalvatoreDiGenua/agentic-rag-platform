"""Versioned schema upgrades; adoption of an existing schema is explicit."""

import argparse
import json
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, inspect, text
from sqlalchemy.schema import BLANK_SCHEMA

from . import initialize_db  # noqa: F401 (register pgvector's reflection types)
from .connection import get_engine

MIGRATIONS = Path(__file__).parents[2] / "migrations"
BASELINE = "20261113_baseline"


def _constraints(connection, schema: str) -> set[tuple]:
    # PostgreSQL deparses each expression with its own schema on the search
    # path. Equivalent local references stay unqualified for comparison.
    return {
        tuple(row)
        for row in connection.execute(
            text("""
                SELECT rel.relname, con.contype,
                       CASE WHEN con.contype = 'c' THEN con.conname END,
                       pg_get_constraintdef(con.oid)
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace ns ON ns.oid = rel.relnamespace
                WHERE ns.nspname = :schema AND con.contype IN ('p', 'c')
                """),
            {"schema": schema},
        )
    }


def _set_search_path(connection, value: str) -> None:
    connection.execute(
        text("SELECT set_config('search_path', :path, true)"), {"path": value}
    )


def _indexes(connection, schema: str) -> list[tuple]:
    # Alembic's PostgreSQL comparator does not compare the predicate or the
    # access method. Compare the database definitions inside each search path.
    return [
        tuple(row)
        for row in connection.execute(
            text("""
                SELECT rel.relname, idx.relname, am.amname,
                       i.indisunique, i.indnullsnotdistinct, i.indisvalid,
                       i.indisready, i.indislive, i.indnkeyatts,
                       i.indclass::oid[], i.indcollation::oid[], i.indoption::smallint[],
                       pg_get_expr(i.indpred, i.indrelid),
                       ARRAY(
                           SELECT pg_get_indexdef(i.indexrelid, n, false)
                           FROM generate_series(1, i.indnatts) AS n ORDER BY n
                       ),
                       ARRAY(SELECT option FROM unnest(idx.reloptions) AS option ORDER BY option)
                FROM pg_index i
                JOIN pg_class rel ON rel.oid = i.indrelid
                JOIN pg_class idx ON idx.oid = i.indexrelid
                JOIN pg_namespace ns ON ns.oid = rel.relnamespace
                JOIN pg_am am ON am.oid = idx.relam
                WHERE ns.nspname = :schema AND rel.relname <> 'alembic_version'
                ORDER BY rel.relname, idx.relname
                """),
            {"schema": schema},
        )
    ]


def _matches_frozen_baseline(connection, schema: str) -> bool:
    statements = json.loads(
        (MIGRATIONS / "versions" / f"{BASELINE}.json").read_text(encoding="utf-8")
    )
    # Lo schema temporaneo riproduce la revisione storica con le definizioni generate da
    # PostgreSQL.
    reference = "baseline_reference_" + uuid4().hex
    quoted = connection.dialect.identifier_preparer.quote(reference)
    original_path = connection.scalar(text("SHOW search_path"))
    connection.exec_driver_sql(f"CREATE SCHEMA {quoted}")
    _set_search_path(connection, f"{quoted}, {original_path}")
    for statement in statements:
        # The vector type is already installed in any adoptable baseline.
        if not statement.startswith("CREATE EXTENSION "):
            connection.exec_driver_sql(statement)
    reflected = MetaData()
    reflected.reflect(connection, schema=reference, postgresql_ignore_search_path=True)
    expected_constraints = _constraints(connection, reference)
    expected_indexes = _indexes(connection, reference)
    _set_search_path(connection, original_path)
    connection.exec_driver_sql(f"DROP SCHEMA {quoted} CASCADE")

    def normalize_reference(_table, _schema, _constraint, referred_schema):
        return BLANK_SCHEMA if referred_schema == reference else referred_schema

    expected = MetaData()
    for table in reflected.tables.values():
        table.to_metadata(expected, schema=None, referred_schema_fn=normalize_reference)
    # Reflection loses the original deferred DDL for the baseline's FK cycle.
    for constraint in expected.tables["collections"].foreign_key_constraints:
        if constraint.name == "fk_collection_active_ontology":
            constraint.use_alter = True
    comparison = MigrationContext.configure(
        connection,
        opts={
            "compare_type": True,
            "compare_server_default": True,
            "include_name": lambda name, type_, _: (
                type_ != "table" or name != "alembic_version"
            ),
        },
    )
    return not compare_metadata(comparison, expected) and (
        _constraints(connection, schema) == expected_constraints
        and _indexes(connection, schema) == expected_indexes
    )


def migration_config(connection=None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    if connection is not None:
        config.attributes["version_table_schema"] = inspect(
            connection
        ).default_schema_name
    return config


def upgrade_schema(engine=None, *, stamp_existing: bool = False) -> None:
    engine = engine if engine is not None else get_engine()
    with engine.begin() as connection:
        config = migration_config(connection)
        schema = config.attributes["version_table_schema"]
        context = MigrationContext.configure(
            connection,
            opts={"version_table_schema": schema},
        )
        tables = set(inspect(connection).get_table_names(schema=schema)) - {
            "alembic_version"
        }
        # Lo schema esistente riceve una revisione solo dopo il confronto con la
        # versione storica attesa.
        if context.get_current_revision() is None and tables:
            if not stamp_existing:
                raise ValueError(
                    "Existing unversioned schema requires explicit --stamp-existing."
                )
            if not _matches_frozen_baseline(connection, schema):
                raise ValueError(
                    "Existing schema differs from the frozen baseline; refusing to stamp."
                )
            command.stamp(config, BASELINE)
        command.upgrade(config, "head")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stamp-existing",
        action="store_true",
        help="Adopt a reviewed existing schema after Alembic comparison.",
    )
    args = parser.parse_args()
    upgrade_schema(stamp_existing=args.stamp_existing)


if __name__ == "__main__":
    main()

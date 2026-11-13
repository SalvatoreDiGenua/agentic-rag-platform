"""Versioned schema upgrades; adoption of an existing schema is explicit."""

import argparse
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Column, MetaData, Table, inspect, text

from ..dependencies.database import get_engine
from .initialize_db import Base


def _constraints_match(connection) -> bool:
    # Ask PostgreSQL to normalize both expressions; text rewrites cannot safely
    # compare casts, quoting and parentheses in reflected CHECK constraints.
    inspector = inspect(connection)
    schema = inspector.default_schema_name
    for table in Base.metadata.sorted_tables:
        if inspector.get_pk_constraint(table.name, schema=schema)[
            "constrained_columns"
        ] != list(table.primary_key.columns.keys()):
            return False
        checks = [
            item for item in table.constraints if isinstance(item, CheckConstraint)
        ]
        if not checks:
            continue
        probe = Table(
            "baseline_check_" + uuid4().hex,
            MetaData(),
            *(Column(column.name, column.type) for column in table.columns),
            *(CheckConstraint(str(item.sqltext), name=item.name) for item in checks),
            prefixes=["TEMPORARY"],
            postgresql_on_commit="DROP",
        )
        probe.create(connection)
        temporary_schema = connection.scalar(
            text("SELECT pg_my_temp_schema()::regnamespace::text")
        )
        expected = {
            item["name"]: item["sqltext"]
            for item in inspector.get_check_constraints(
                probe.name, schema=temporary_schema
            )
        }
        actual = {
            item["name"]: item["sqltext"]
            for item in inspector.get_check_constraints(table.name, schema=schema)
        }
        probe.drop(connection)
        if expected != actual:
            return False
    return True


def migration_config(connection=None) -> Config:
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).parents[2] / "migrations")
    )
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
        context = MigrationContext.configure(
            connection,
            opts={"version_table_schema": config.attributes["version_table_schema"]},
        )
        tables = set(
            inspect(connection).get_table_names(
                schema=config.attributes["version_table_schema"]
            )
        ) - {"alembic_version"}
        if context.get_current_revision() is None and tables:
            if not stamp_existing:
                raise ValueError(
                    "Existing unversioned schema requires explicit --stamp-existing."
                )
            differences = compare_metadata(
                MigrationContext.configure(
                    connection,
                    opts={
                        "compare_type": True,
                        "compare_server_default": True,
                        "include_name": lambda name, type_, parents: (
                            type_ != "table" or name in tables
                        ),
                        "autogenerate_plugins": [
                            "alembic.autogenerate.*",
                            "alembic.ext.checkconstraint_byname",
                        ],
                    },
                ),
                Base.metadata,
            )
            if differences or not _constraints_match(connection):
                raise ValueError(
                    "Existing schema differs from the ORM baseline; refusing to stamp."
                )
            command.stamp(config, "20261113_baseline")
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

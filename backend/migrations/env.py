from alembic import context

from app.database.initialize_db import Base

config = context.config


def run(connection):
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        compare_server_default=True,
        version_table_schema=config.attributes.get("version_table_schema"),
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get("connection") is not None:
    # Alembic riusa la transazione aperta dal comando applicativo.
    run(config.attributes["connection"])
else:
    from app.database.connection import get_engine

    with get_engine().begin() as connection:
        run(connection)

"""Index document leaves for PostgreSQL full-text search."""

from alembic import op

revision = "20261121_document_fts"
down_revision = "20261113_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    # L'indice parziale copre solo i frammenti foglia, che hanno un embedding.
    op.execute(
        "CREATE INDEX ix_document_chunks_text_fts ON document_chunks "
        "USING gin (to_tsvector('simple', text)) WHERE embedding IS NOT NULL"
    )


def downgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index("ix_document_chunks_text_fts", table_name="document_chunks")

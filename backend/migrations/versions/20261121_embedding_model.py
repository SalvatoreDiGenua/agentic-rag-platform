"""Record the embedding model for newly embedded documents."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_embedding_model"
down_revision = "20261121_document_fts"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    # I documenti già indicizzati mantengono un modello sconosciuto fino al ricalcolo
    # dei vettori.
    op.add_column("documents", sa.Column("embedding_model", sa.String(), nullable=True))


def downgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column("documents", "embedding_model")

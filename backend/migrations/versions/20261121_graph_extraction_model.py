"""Track which model produced a document's extraction checkpoints."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_graph_extraction_model"
down_revision = "20261121_embedding_model"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    # Il modello registrato permette di riconoscere i checkpoint compatibili durante la
    # ripresa.
    op.add_column(
        "document_graph_work", sa.Column("extraction_model", sa.String(), nullable=True)
    )


def downgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column("document_graph_work", "extraction_model")

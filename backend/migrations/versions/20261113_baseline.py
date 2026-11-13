"""Frozen pre-migration schema; never import live ORM models in this revision."""

import json
from pathlib import Path

from alembic import op

revision = "20261113_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    statements = json.loads(
        Path(__file__).with_name("20261113_baseline.json").read_text(encoding="utf-8")
    )
    for statement in statements:
        op.execute(statement)


def downgrade():
    raise RuntimeError(
        "Baseline downgrade is destructive and is deliberately disabled."
    )

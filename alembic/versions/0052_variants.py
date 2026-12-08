"""Versions to choose from (migration 0052).

The AI can write two or three alternatives of a page, an email or a social post. Rows
that share ``variant_group`` are alternatives of one piece and ``variant_label`` is the
letter the client sees (A, B, C). Keeping one removes the others.
"""

from alembic import op
import sqlalchemy as sa

revision = "0052_variants"
down_revision = "0051_social_planner"
branch_labels = None
depends_on = None

TABLES = ("deliverables", "social_posts")
COLUMNS = ("variant_group", "variant_label")


def upgrade():
    bind = op.get_bind()
    for table in TABLES:
        existing = {column["name"] for column in sa.inspect(bind).get_columns(table)}
        for name in COLUMNS:
            if name not in existing:
                op.add_column(table, sa.Column(name, sa.Text(), nullable=False,
                                               server_default=sa.text("''")))


def downgrade():
    bind = op.get_bind()
    for table in reversed(TABLES):
        existing = {column["name"] for column in sa.inspect(bind).get_columns(table)}
        for name in reversed(COLUMNS):
            if name in existing:
                op.drop_column(table, name)

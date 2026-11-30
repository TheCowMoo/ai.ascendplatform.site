"""Workspace setup completion on the client (migration 0046).

The spoken welcome is per account. The business profile, however, belongs to the
whole client, so the guided setup needs an org-level completion state. Existing
clients are backfilled as complete: a new release must not replay a wizard for
every workspace that was already using the product.
"""

from alembic import op
import sqlalchemy as sa

revision = "0046_client_setup"
down_revision = "0045_suggestions"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in
               sa.inspect(bind).get_columns("orgs")}
    if "setup_completed_at" not in columns:
        op.add_column("orgs", sa.Column("setup_completed_at", sa.Text(), nullable=True))
    if "setup_dismissed_at" not in columns:
        op.add_column("orgs", sa.Column("setup_dismissed_at", sa.Text(), nullable=True))
    op.execute(
        "UPDATE orgs SET setup_completed_at = created_at "
        "WHERE setup_completed_at IS NULL"
    )


def downgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in
               sa.inspect(bind).get_columns("orgs")}
    if "setup_dismissed_at" in columns:
        op.drop_column("orgs", "setup_dismissed_at")
    if "setup_completed_at" in columns:
        op.drop_column("orgs", "setup_completed_at")

"""Per-answer assistant suggestions (migration 0045).

The client-wide recommendation batch is intentionally separate. This table holds the
chips shown under one completed answer, keyed by the job that produced it.
"""

from alembic import op
import sqlalchemy as sa

revision = "0045_suggestions"
down_revision = "0044_recommendations"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "suggestion_turns" in sa.inspect(bind).get_table_names():
        return
    now_default = (sa.text("(to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))")
                   if bind.dialect.name == "postgresql"
                   else sa.text("(datetime('now'))"))
    op.create_table(
        "suggestion_turns",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("session_id", sa.Integer()),
        sa.Column("surface", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("context_json", sa.Text(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("payload", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("source", sa.Text(), nullable=False, server_default=sa.text("'rules'")),
        sa.Column("generated_at", sa.Text(), nullable=False, server_default=now_default),
        sa.Column("ai_at", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.Text(), nullable=False, server_default=now_default),
        sa.Column("updated_at", sa.Text(), nullable=False, server_default=now_default),
    )
    op.create_index("idx_suggestion_turns_org_created", "suggestion_turns",
                    ["org_id", "created_at"])


def downgrade():
    op.drop_index("idx_suggestion_turns_org_created", table_name="suggestion_turns")
    op.drop_table("suggestion_turns")

"""Activity feed and weekly summary (migration 0048).

The console gained a bell that lists what happened in a client's workspace. Each person
needs a "seen up to" mark for the unread count, an opt-out for the weekly summary email
and the time that email was last sent, so the scheduler sends it at most once a week.
"""

from alembic import op
import sqlalchemy as sa

revision = "0048_activity_feed"
down_revision = "0047_email_schedule"
branch_labels = None
depends_on = None

COLUMNS = (
    ("notifications_seen_at", sa.Text(), None),
    ("weekly_digest", sa.Integer(), sa.text("1")),
    ("digest_sent_at", sa.Text(), None),
)


def upgrade():
    bind = op.get_bind()
    existing = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    for name, type_, default in COLUMNS:
        if name in existing:
            continue
        if default is None:
            op.add_column("users", sa.Column(name, type_, nullable=True))
        else:
            op.add_column("users", sa.Column(
                name, type_, nullable=False, server_default=default))


def downgrade():
    bind = op.get_bind()
    existing = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    for name, _type, _default in reversed(COLUMNS):
        if name in existing:
            op.drop_column("users", name)

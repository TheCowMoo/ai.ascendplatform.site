"""Scheduled email sending (migration 0047).

An email deliverable could be marked ``scheduled`` but nothing ever sent it: the status
was a label, not a timer. These columns give it a send time, an explicit recipient list
and an atomic claim, so the scheduler sends each scheduled email exactly once.
"""

from alembic import op
import sqlalchemy as sa

revision = "0047_email_schedule"
down_revision = "0046_client_setup"
branch_labels = None
depends_on = None

COLUMNS = (
    ("send_at", sa.Text(), None),
    ("recipients", sa.Text(), sa.text("''")),
    ("send_claimed_at", sa.Text(), None),
    ("send_result", sa.Text(), sa.text("''")),
)


def upgrade():
    bind = op.get_bind()
    existing = {column["name"] for column in
                sa.inspect(bind).get_columns("deliverables")}
    for name, type_, default in COLUMNS:
        if name in existing:
            continue
        if default is None:
            op.add_column("deliverables", sa.Column(name, type_, nullable=True))
        else:
            op.add_column("deliverables", sa.Column(
                name, type_, nullable=False, server_default=default))


def downgrade():
    bind = op.get_bind()
    existing = {column["name"] for column in
                sa.inspect(bind).get_columns("deliverables")}
    for name, _type, _default in reversed(COLUMNS):
        if name in existing:
            op.drop_column("deliverables", name)

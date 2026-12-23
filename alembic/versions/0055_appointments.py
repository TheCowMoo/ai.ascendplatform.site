"""Chatbot appointments (migration 0055).

``appointments`` holds what the website chatbot booked on a client's calendar: who, when,
which conversation, and the calendar service's id for the booking.
"""

from alembic import op
from sqlalchemy import inspect

revision = "0055_appointments"
down_revision = "0054_placeholder_rates"
branch_labels = None
depends_on = None

TABLES = ("appointments",)


def upgrade():
    from db import metadata

    for name in TABLES:
        metadata.tables[name].create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    existing = set(inspect(op.get_bind()).get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)

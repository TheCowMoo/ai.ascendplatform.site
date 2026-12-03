"""Search Console link and PageSpeed history (migration 0050).

``search_console_sites`` binds a client to its Google Search Console property and caches
the last 28 days of search numbers; ``page_speed_checks`` keeps PageSpeed results for the
client's pages so a slower site shows up as a change, not a mystery.
"""

from alembic import op
from sqlalchemy import inspect

revision = "0050_search_presence"
down_revision = "0049_google_listing"
branch_labels = None
depends_on = None

TABLES = ("search_console_sites", "page_speed_checks")


def upgrade():
    from db import metadata

    for name in TABLES:
        metadata.tables[name].create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    existing = set(inspect(op.get_bind()).get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)

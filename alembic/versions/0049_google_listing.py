"""Google Business Profile listing and reviews (migration 0049).

A client can link its Google listing (Search and Maps). ``google_listings`` binds the
client to one Google location and the grant that manages it; ``google_reviews`` mirrors
the listing's reviews so the AI can draft replies and the activity feed can show them.
"""

from alembic import op
from sqlalchemy import inspect

revision = "0049_google_listing"
down_revision = "0048_activity_feed"
branch_labels = None
depends_on = None

TABLES = ("google_listings", "google_reviews")


def upgrade():
    from db import metadata

    for name in TABLES:
        metadata.tables[name].create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    existing = set(inspect(op.get_bind()).get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)

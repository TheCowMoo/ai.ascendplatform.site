"""Social media planner (migration 0051).

``social_plans`` groups a batch of planned posts; ``social_posts`` holds one post per
network with its caption, media, UTC time, approval and the scheduling service's id and
status.
"""

from alembic import op
from sqlalchemy import inspect

revision = "0051_social_planner"
down_revision = "0050_search_presence"
branch_labels = None
depends_on = None

TABLES = ("social_plans", "social_posts")


def upgrade():
    from db import metadata

    for name in TABLES:
        metadata.tables[name].create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    existing = set(inspect(op.get_bind()).get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)

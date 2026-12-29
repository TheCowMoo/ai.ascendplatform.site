"""The web stream's measurement ID on a GA4 property (migration 0056).

A property without a Tag Manager container is tagged with the plain Google tag
(gtag.js), which only needs the stream's ``G-`` id. It was never stored, so a site
could only be tagged through Tag Manager.
"""

from alembic import op
import sqlalchemy as sa

revision = "0056_measurement_id"
down_revision = "0055_appointments"
branch_labels = None
depends_on = None

TABLE = "analytics_properties"
COLUMN = "measurement_id"


def upgrade():
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}
    if COLUMN not in existing:
        op.add_column(TABLE, sa.Column(COLUMN, sa.Text(), nullable=False,
                                       server_default=sa.text("''")))


def downgrade():
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}
    if COLUMN in existing:
        op.drop_column(TABLE, COLUMN)

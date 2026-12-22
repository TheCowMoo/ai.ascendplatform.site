"""Remove placeholder prices from the rate card (migration 0054).

Models saved at $0.001 per million tokens or less were placeholders: no provider sells
tokens at that price, and clients were charged about a thousandth of what their work cost.
Without a row the published price in ``rates.BUILT_IN`` applies. Past events keep the
credits they were charged.
"""

from alembic import op

revision = "0054_placeholder_rates"
down_revision = "0053_google_connections"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DELETE FROM rate_card WHERE kind = 'model' "
               "AND input_per_1m <= 0.001 AND output_per_1m <= 0.001")


def downgrade():
    pass          # the placeholders are not worth restoring

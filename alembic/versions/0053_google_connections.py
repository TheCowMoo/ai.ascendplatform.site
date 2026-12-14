"""Google Drive and Google Photos connections (migration 0053).

``google_connections`` is one person's grant for one service in one client. It is
separate from ``oauth_connections`` so the Analytics grant keeps its own scopes and
callback. ``google_picked_files`` records only what that person picked in Google's own
picker, and which Media item each became.
"""

from alembic import op

revision = "0053_google_connections"
down_revision = "0052_variants"
branch_labels = None
depends_on = None

TABLES = ("google_connections", "google_picked_files")


def upgrade():
    from db import metadata

    bind = op.get_bind()
    for name in TABLES:
        metadata.tables[name].create(bind, checkfirst=True)


def downgrade():
    from db import metadata

    bind = op.get_bind()
    for name in reversed(TABLES):
        metadata.tables[name].drop(bind, checkfirst=True)

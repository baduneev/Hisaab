"""Shared sign-in counters and spent bot-check challenges (needed when several API instances run)."""
from alembic import op
import sqlalchemy as sa

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("auth_throttle"):
        return
    op.create_table(
        "auth_throttle",
        sa.Column("key", sa.String(160), primary_key=True),
        sa.Column("bucket", sa.Integer, nullable=False),
        sa.Column("count", sa.Integer, nullable=False),
    )


def downgrade():
    op.drop_table("auth_throttle")

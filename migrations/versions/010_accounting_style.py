"""Companies choose simple (default) or advanced accounting screens."""
from alembic import op
import sqlalchemy as sa

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("tenants")}
    if "advanced_accounting" not in columns:
        op.add_column("tenants", sa.Column("advanced_accounting", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("tenants", "advanced_accounting")

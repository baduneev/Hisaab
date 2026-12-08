"""Products can carry a price rule: by area (rate per square foot or metre) or by quantity tiers."""
from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("products")}
    if "pricing" not in columns:
        op.add_column("products", sa.Column("pricing", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("products", "pricing")

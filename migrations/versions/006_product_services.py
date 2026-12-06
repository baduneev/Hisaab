"""Products can be services or made-to-order work that hold no stock."""
from alembic import op
import sqlalchemy as sa

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("products")}
    if "track_stock" not in columns:
        op.add_column("products", sa.Column("track_stock", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_column("products", "track_stock")

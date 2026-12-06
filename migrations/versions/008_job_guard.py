"""Let posted documents change only their job status and delivery date; everything else stays immutable."""
from alembic import op
from api.db_guards import install_guards

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    install_guards(op.get_bind())


def downgrade():
    pass

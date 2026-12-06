"""Job tracking on sales (status, delivery date) and company contact details for printed invoices."""
from alembic import op
import sqlalchemy as sa

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("documents")}
    if "job_status" not in columns:
        op.add_column("documents", sa.Column("job_status", sa.String(20), nullable=True))
    if "delivery_date" not in columns:
        op.add_column("documents", sa.Column("delivery_date", sa.Date(), nullable=True))
    tenant = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("tenants")}
    for name, length in [("phone", 40), ("email", 254), ("invoice_note", 600)]:
        if name not in tenant:
            op.add_column("tenants", sa.Column(name, sa.String(length), nullable=False, server_default=""))


def downgrade():
    for name in ["invoice_note", "email", "phone"]:
        op.drop_column("tenants", name)
    op.drop_column("documents", "delivery_date")
    op.drop_column("documents", "job_status")

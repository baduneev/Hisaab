"""Every ledger line belongs to a warehouse; staff can be assigned one.

The backfill below is written against the tables as they are at this revision, not against
api/ code, so it keeps doing the same thing when the app changes later.
"""
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from alembic import op
import sqlalchemy as sa

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None

# Marks the inventory journals this migration posts for old transfers (the app's own start "Stock moved "), so downgrade can find them.
TRANSFER_DESCRIPTION = "Earlier transfer: stock moved "
CENT = Decimal("0.01")
# Never assign to a warehouse: these carry one only when they have lines, and post nothing.
NO_WAREHOUSE_KINDS = {"quotation", "purchase_order"}
# Money entries that, with no invoice or bill to follow, are put in the first warehouse: the owner is told once.
GUESSED_KINDS = {"receipt", "payment", "expense", "journal", "opening_balance"}
NOTICE_ACTION = "warehouse.backfill"
# SQLite rebuilds the table for these changes and would drop this unnamed check otherwise.
LINE_CHECKS = (sa.CheckConstraint("debit >= 0 AND credit >= 0 AND NOT (debit > 0 AND credit > 0)"),)

warehouses = sa.table("warehouses", sa.column("id"), sa.column("tenant_id"), sa.column("name"), sa.column("branch"))
documents = sa.table("documents", sa.column("id"), sa.column("tenant_id"), sa.column("kind"), sa.column("status"), sa.column("date", sa.Date),
                     sa.column("number"), sa.column("warehouse_id"), sa.column("reference_id"))
allocations = sa.table("allocations", sa.column("id"), sa.column("payment_id"), sa.column("document_id"), sa.column("allocated_on", sa.Date))
journals = sa.table("journals", sa.column("id"), sa.column("tenant_id"), sa.column("document_id"), sa.column("date", sa.Date), sa.column("description"))
ledger_lines = sa.table("ledger_lines", sa.column("id"), sa.column("tenant_id"), sa.column("journal_id"), sa.column("account"),
                        sa.column("debit", sa.Numeric(20, 2)), sa.column("credit", sa.Numeric(20, 2)), sa.column("contact_id"), sa.column("warehouse_id"))
audit = sa.table("audit", sa.column("id"), sa.column("tenant_id"), sa.column("user_id"), sa.column("action"), sa.column("record_id"),
                 sa.column("details", sa.JSON), sa.column("created_at", sa.DateTime(timezone=True)))
stock_movements = sa.table("stock_movements", sa.column("document_id"), sa.column("warehouse_id"), sa.column("value", sa.Numeric(20, 2)))


def _columns(connection, table):
    return {c["name"] for c in sa.inspect(connection).get_columns(table)}


def _guards(connection, enabled):
    """Turn the PostgreSQL accounting guards off while history is rewritten, then back on.

    The balance guard runs a whole-company check per changed row, which would make this
    migration quadratic; the same checks run once at the end of the backfill instead.
    """
    if connection.dialect.name != "postgresql":
        return
    for table in ("documents", "journals", "ledger_lines"):
        names = connection.execute(sa.text("SELECT tgname FROM pg_trigger WHERE tgrelid = CAST(:t AS regclass) AND NOT tgisinternal"), {"t": table}).scalars()
        for name in names:
            if name in {"immutable_guard", "source_draft_guard", "balanced_guard"}:
                connection.execute(sa.text(f"ALTER TABLE {table} {'ENABLE' if enabled else 'DISABLE'} TRIGGER {name}"))


def _first_warehouses(connection):
    """Each company's first warehouse, in the order the warehouse list shows them (by name)."""
    first = {}
    for row in connection.execute(sa.select(warehouses.c.tenant_id, warehouses.c.id).order_by(warehouses.c.tenant_id, warehouses.c.name)):
        first.setdefault(row.tenant_id, row.id)
    return first


def _first_warehouse(connection, first, tenant_id):
    if tenant_id not in first:
        # Every company gets a warehouse on sign-up; this covers any made before that.
        first[tenant_id] = str(uuid4())
        connection.execute(warehouses.insert().values(id=first[tenant_id], tenant_id=tenant_id, name="Main warehouse", branch="Main branch"))
    return first[tenant_id]


def _money(value):
    return Decimal(str(value or 0)).quantize(CENT)


def backfill(connection):
    """Put every document, ledger line and old transfer in the warehouse where it happened."""
    _guards(connection, False)
    first = _first_warehouses(connection)
    docs = {row.id: row for row in connection.execute(sa.select(documents))}
    settled = {}
    for row in connection.execute(sa.select(allocations.c.payment_id, allocations.c.document_id).order_by(allocations.c.allocated_on, allocations.c.id)):
        settled.setdefault(row.payment_id, row.document_id)
    found = {}
    guessed = {}

    def warehouse_of(doc_id, seen=()):
        # The document's own warehouse; else that of the first invoice or bill it settles;
        # else that of the document it refers to.
        if doc_id in found:
            return found[doc_id]
        doc = docs[doc_id]
        result = doc.warehouse_id
        for other in (settled.get(doc_id), doc.reference_id):
            if result:
                break
            if other in docs and other not in seen:
                result = warehouse_of(other, (*seen, doc_id))
        found[doc_id] = result
        return result

    for doc in docs.values():
        if doc.warehouse_id or doc.kind in NO_WAREHOUSE_KINDS:
            continue
        warehouse_id = warehouse_of(doc.id)
        if not warehouse_id:
            warehouse_id = _first_warehouse(connection, first, doc.tenant_id)
            if doc.kind in GUESSED_KINDS:
                guessed[doc.tenant_id] = guessed.get(doc.tenant_id, 0) + 1
        connection.execute(documents.update().where(documents.c.id == doc.id).values(warehouse_id=warehouse_id))

    document_warehouse = (sa.select(documents.c.warehouse_id).select_from(journals.join(documents, documents.c.id == journals.c.document_id))
                          .where(journals.c.id == ledger_lines.c.journal_id).scalar_subquery())
    connection.execute(ledger_lines.update().where(ledger_lines.c.warehouse_id.is_(None)).values(warehouse_id=document_warehouse))
    for tenant_id in connection.execute(sa.select(ledger_lines.c.tenant_id).where(ledger_lines.c.warehouse_id.is_(None)).distinct()).scalars().all():
        connection.execute(ledger_lines.update().where(ledger_lines.c.tenant_id == tenant_id, ledger_lines.c.warehouse_id.is_(None))
                           .values(warehouse_id=_first_warehouse(connection, first, tenant_id)))

    _record_guesses(connection, first, guessed)
    _post_transfer_journals(connection)
    _check_warehouses_balance(connection)
    _guards(connection, True)


def _record_guesses(connection, first, guessed):
    """For companies with 2+ warehouses, note how many entries were put in the first one (shown once to the owner)."""
    names = {row.id: row.name for row in connection.execute(sa.select(warehouses.c.id, warehouses.c.name))}
    for tenant_id, count in guessed.items():
        owned = connection.execute(sa.select(sa.func.count()).select_from(warehouses).where(warehouses.c.tenant_id == tenant_id)).scalar()
        if owned < 2:
            continue
        connection.execute(audit.insert().values(id=str(uuid4()), tenant_id=tenant_id, user_id="migration", action=NOTICE_ACTION, record_id=first[tenant_id],
                                                 details={"warehouse": names[first[tenant_id]], "count": count}, created_at=datetime.now(timezone.utc)))


def _post_transfer_journals(connection):
    """Old transfers moved stock but posted nothing. Post A: Cr 1200, Dr 1900; B: Dr 1200, Cr 1900."""
    has_journal = sa.select(journals.c.id).where(journals.c.document_id == documents.c.id).exists()
    transfers = connection.execute(sa.select(documents).where(documents.c.kind == "transfer", documents.c.status == "posted", ~has_journal)).all()
    names = {row.id: row.name for row in connection.execute(sa.select(warehouses.c.id, warehouses.c.name))}
    for doc in transfers:
        moved = connection.execute(sa.select(stock_movements.c.warehouse_id, sa.func.sum(stock_movements.c.value))
                                   .where(stock_movements.c.document_id == doc.id).group_by(stock_movements.c.warehouse_id)).all()
        into = [(warehouse_id, _money(value)) for warehouse_id, value in moved if warehouse_id != doc.warehouse_id and _money(value) > 0]
        if not into:
            continue
        destination, value = into[0]
        journal_id = str(uuid4())
        description = f"{TRANSFER_DESCRIPTION}{doc.number or ''} from {names.get(doc.warehouse_id, '')} to {names.get(destination, '')}"[:300]
        connection.execute(journals.insert().values(id=journal_id, tenant_id=doc.tenant_id, document_id=doc.id, date=doc.date, description=description))
        zero = Decimal("0")
        connection.execute(ledger_lines.insert(), [
            {"id": str(uuid4()), "tenant_id": doc.tenant_id, "journal_id": journal_id, "account": account, "debit": debit, "credit": credit, "contact_id": None, "warehouse_id": warehouse_id}
            for warehouse_id, account, debit, credit in [
                (doc.warehouse_id, "1200", zero, value), (doc.warehouse_id, "1900", value, zero),
                (destination, "1200", value, zero), (destination, "1900", zero, value),
            ]
        ])


def _check_warehouses_balance(connection):
    unbalanced = connection.execute(sa.select(ledger_lines.c.tenant_id, ledger_lines.c.warehouse_id)
                                    .group_by(ledger_lines.c.tenant_id, ledger_lines.c.warehouse_id)
                                    .having(sa.func.round(sa.func.sum(ledger_lines.c.debit - ledger_lines.c.credit), 2) != 0)).all()
    if unbalanced:
        raise RuntimeError(f"Ledger does not balance per warehouse after the backfill: {unbalanced[:5]}")


def upgrade():
    connection = op.get_bind()
    if "warehouse_id" not in _columns(connection, "users"):
        with op.batch_alter_table("users") as batch:
            batch.add_column(sa.Column("warehouse_id", sa.String(36), nullable=True))
            batch.create_foreign_key("fk_users_warehouse_id", "warehouses", ["warehouse_id"], ["id"])
    if "warehouse_id" not in _columns(connection, "ledger_lines"):
        with op.batch_alter_table("ledger_lines", table_args=LINE_CHECKS) as batch:
            batch.add_column(sa.Column("warehouse_id", sa.String(36), nullable=True))
            batch.create_foreign_key("fk_ledger_lines_warehouse_id", "warehouses", ["warehouse_id"], ["id"])
            batch.create_index("ix_ledger_lines_warehouse_id", ["warehouse_id"])
    backfill(connection)
    with op.batch_alter_table("ledger_lines", table_args=LINE_CHECKS) as batch:
        batch.alter_column("warehouse_id", existing_type=sa.String(36), nullable=False)


def _made_here(connection):
    made = (sa.select(journals.c.id).select_from(journals.join(documents, documents.c.id == journals.c.document_id))
            .where(documents.c.kind == "transfer", journals.c.description.like(TRANSFER_DESCRIPTION + "%")))
    return connection.execute(made).scalars().all()


def _refuse_if_in_use(connection):
    """Going back would drop the warehouse on every line, which breaks books that use 'Between warehouses'."""
    moved = connection.execute(sa.select(sa.func.count()).select_from(documents).where(documents.c.kind == "cash_transfer")).scalar()
    between = sa.select(sa.func.count()).select_from(ledger_lines).where(ledger_lines.c.account == "1900")
    ids = _made_here(connection)
    if ids:
        between = between.where(ledger_lines.c.journal_id.not_in(ids))
    if moved or connection.execute(between).scalar():
        raise RuntimeError("Cannot go back: this database already uses Move money between warehouses or has entries in 'Between warehouses' "
                           "(account 1900) that this migration did not post. Going back would lose which warehouse they belong to. Restore a backup taken before upgrading instead.")


def downgrade():
    connection = op.get_bind()
    _refuse_if_in_use(connection)
    _guards(connection, False)
    ids = _made_here(connection)
    if ids:
        connection.execute(ledger_lines.delete().where(ledger_lines.c.journal_id.in_(ids)))
        connection.execute(journals.delete().where(journals.c.id.in_(ids)))
    _guards(connection, True)
    indexes = {i["name"] for i in sa.inspect(connection).get_indexes("ledger_lines")}
    with op.batch_alter_table("ledger_lines", table_args=LINE_CHECKS) as batch:
        if "ix_ledger_lines_warehouse_id" in indexes:
            batch.drop_index("ix_ledger_lines_warehouse_id")
        batch.drop_column("warehouse_id")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("warehouse_id")

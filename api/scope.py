"""Which warehouse a person sees and works in.

Owner and Accountant see every warehouse and may narrow a screen to one with ?warehouse=.
Staff (Sales, Warehouse, Viewer) with an assigned warehouse see only that one: any warehouse
they ask for is ignored, and another warehouse's document answers 404, like another company's.
A user without an assigned warehouse sees all of them, whatever the role.
"""
from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import object_session
from . import models as m
from .accounting import owned, warehouse_names

STAFF = {"Sales", "Warehouse", "Viewer"}
# Two-warehouse documents: they show in the lists of both ends.
TRANSFERS = ("transfer", "cash_transfer")


def assigned(user):
    """The warehouse this person is held to, or None when they may see all of them."""
    return user.warehouse_id if user.role in STAFF and user.warehouse_id else None


def scope(user: m.User, requested: str = "", db=None) -> str | None:
    """The warehouse to show: a staff member's own, else the requested one (checked), else None for all."""
    own = assigned(user)
    if own:
        return own
    if not requested:
        return None
    return owned(db or object_session(user), m.Warehouse, requested, user.tenant_id).id


def destination(doc):
    return (doc.payload or {}).get("destination_id") if doc.kind in TRANSFERS else None


def visible(user, doc) -> bool:
    own = assigned(user)
    return not own or doc.warehouse_id == own or destination(doc) == own


def document_filter(warehouse_id):
    """Documents of one warehouse, including transfers arriving there."""
    return or_(m.Document.warehouse_id == warehouse_id,
               and_(m.Document.kind.in_(TRANSFERS), m.Document.payload["destination_id"].as_string() == warehouse_id))


def readable(db, user, doc_id):
    """A document this person may look at; another warehouse's is not found."""
    doc = owned(db, m.Document, doc_id, user.tenant_id)
    if not visible(user, doc):
        raise HTTPException(404, "Record was not found in your company")
    return doc


def refuse_elsewhere(db, user, warehouse_id):
    """Staff record and change things only in their own warehouse."""
    own = assigned(user)
    if own and warehouse_id != own:
        name = warehouse_names(db, [own]).get(own, "another warehouse")
        raise HTTPException(403, f"You work in {name}.")


def workable(db, user, doc_id):
    """A document this person may change or post: theirs to see, and starting in their warehouse."""
    doc = readable(db, user, doc_id)
    refuse_elsewhere(db, user, doc.warehouse_id)
    return doc


def check_input(db, user, data):
    """Hold a staff member's new or changed document to their warehouse. Fills in theirs when none is given."""
    own = assigned(user)
    if not own:
        return data
    if not data.warehouse_id:
        data.warehouse_id = own
    refuse_elsewhere(db, user, data.warehouse_id)
    for line in data.entries:
        if line.warehouse_id:
            refuse_elsewhere(db, user, line.warehouse_id)
    # Documents it settles or corrects must be ones they can see.
    for doc_id in [data.reference_id, *[x.document_id for x in data.allocations]]:
        if doc_id:
            readable(db, user, doc_id)
    return data


def assignable(db, tenant_id, warehouse_id):
    if warehouse_id is not None:
        owned(db, m.Warehouse, warehouse_id, tenant_id)
    return warehouse_id


def warehouse_list(db, tenant_id):
    return [{"id": x.id, "name": x.name} for x in db.scalars(select(m.Warehouse).where(m.Warehouse.tenant_id == tenant_id).order_by(m.Warehouse.name))]


def backfill_notice(db, user):
    """For the Owner, once: how many older entries the upgrade put in the first warehouse. None when dismissed or nothing was guessed."""
    if user.role != "Owner":
        return None
    rows = db.scalars(select(m.Audit).where(m.Audit.tenant_id == user.tenant_id, m.Audit.action.in_(NOTICE_ACTIONS)).order_by(m.Audit.created_at.desc())).all()
    if not rows or rows[0].action != "warehouse.backfill":
        return None
    first = rows[0].details or {}
    return {"warehouse": first.get("warehouse", ""), "count": first.get("count", 0)}


NOTICE_ACTIONS = ("warehouse.backfill", "warehouse.backfill_dismissed")

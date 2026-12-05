"""Provision the first Owner on a fresh pilot database from its trusted host."""
from getpass import getpass
from pathlib import Path
import sys

from sqlalchemy import select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api import accounting, models, schemas
from api.config import settings
from api.security import password_hash


def main():
    if settings.demo_mode or not settings.cookie_secure or settings.tax_billing_enabled:
        sys.exit("Use a clean pilot environment with secure cookies and tax billing disabled.")
    password = getpass("Owner temporary password (12-128 characters): ")
    if password != getpass("Confirm password: "):
        sys.exit("Passwords differ.")
    try:
        details = schemas.Register(company=input("Company: ").strip(), name=input("Owner name: ").strip(),
                                  email=input("Owner email: ").strip(), password=password)
    except ValueError:
        sys.exit("Invalid company, name, email or password.")
    engine, factory = models.database(settings.database_url)
    try:
        with factory.begin() as db:
            db.execute(text("LOCK TABLE tenants IN EXCLUSIVE MODE"))
            if db.scalar(select(models.Tenant.id).limit(1)) is not None:
                sys.exit("An existing company was found. First-owner setup stopped.")
            tenant = models.Tenant(name=details.company)
            db.add(tenant)
            db.flush()
            owner = models.User(tenant_id=tenant.id, name=details.name, email=details.email.lower(),
                                password_hash=password_hash(details.password), role="Owner")
            db.add(owner)
            db.flush()
            db.add(models.Warehouse(tenant_id=tenant.id, name="Main warehouse", branch="Main branch"))
            accounting.audit(db, owner, "company.created", tenant.id)
    finally:
        engine.dispose()
    print("Owner created. Deliver the password through the agreed separate channel.")


if __name__ == "__main__":
    main()

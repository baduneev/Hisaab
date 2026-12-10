"""Administrator commands for deployments where self-registration is disabled.

Create the first company and its Owner on the server:

    python -m api.admin create-company --company "Client Traders" --name "Owner Name" --email owner@example.com

The password is read from the HISAAB_OWNER_PASSWORD environment variable, or
prompted for without echo, so it never appears in shell history.
"""
import argparse
import getpass
import os
import sys
from sqlalchemy import select, text
from . import models as m
from .accounting import audit
from .config import settings
from .schemas import Register
from .security import password_hash


class CompanyExists(ValueError):
    pass


def create_company(db, data: Register):
    """Create an isolated company with its Owner and default warehouse."""
    email = data.email.lower()
    if db.scalar(select(m.User.id).where(m.User.email == email)):
        raise CompanyExists(f"An account with {email} already exists")
    tenant = m.Tenant(name=data.company)
    db.add(tenant)
    db.flush()
    user = m.User(tenant_id=tenant.id, name=data.name, email=email, password_hash=password_hash(data.password), role="Owner")
    db.add(user)
    db.flush()
    db.add(m.Warehouse(tenant_id=tenant.id, name="Main warehouse", branch="Main branch"))
    audit(db, user, "company.created", tenant.id)
    return user


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m api.admin", description="Hisaab administrator commands")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-company", help="Create a company and its Owner account")
    create.add_argument("--company", required=True)
    create.add_argument("--name", required=True, help="Owner's full name")
    create.add_argument("--email", required=True, help="Owner's sign-in email")
    create.add_argument("--first-only", action="store_true", help="Require an empty company list for initial pilot setup")
    fill = commands.add_parser("fill-print-demo", help="Add two months of print-shop sample trading to a demo company")
    fill.add_argument("--email", required=True, help="Sign-in email of a user in the demo company (entries are made as them)")
    fill.add_argument("--rename", help="New name for the demo company")
    args = parser.parse_args(argv)
    if args.command == "fill-print-demo":
        return fill_demo(args)

    password = os.environ.get("HISAAB_OWNER_PASSWORD")
    if not password:
        password = getpass.getpass("Owner password (12+ characters): ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match", file=sys.stderr)
            return 1
    try:
        data = Register(company=args.company, name=args.name, email=args.email, password=password)
    except ValueError:
        print("Invalid company, name, email or password.", file=sys.stderr)
        return 1

    _, factory = m.database(settings.database_url)
    try:
        with factory.begin() as db:
            if args.first_only:
                if db.get_bind().dialect.name == "postgresql":
                    db.execute(text("LOCK TABLE tenants IN EXCLUSIVE MODE"))
                if db.scalar(select(m.Tenant.id).limit(1)) is not None:
                    raise CompanyExists("First-owner setup requires an empty company list")
            user = create_company(db, data)
            print(f"Created company '{data.company}' with Owner {user.email}")
    except CompanyExists as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


def fill_demo(args):
    from .print_demo import NotADemo, fill_print_demo
    _, factory = m.database(settings.database_url)
    try:
        with factory.begin() as db:
            user = db.scalar(select(m.User).where(m.User.email == args.email.lower()))
            if not user:
                raise NotADemo(f"No account with {args.email}")
            added = fill_print_demo(db, user, rename=args.rename)
            print(f"Added demo data to '{db.get(m.Tenant, user.tenant_id).name}': {added}")
    except NotADemo as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

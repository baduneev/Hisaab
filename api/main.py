from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import csv
import json
import logging
import secrets
import time
from pathlib import Path
from urllib.parse import quote
from types import SimpleNamespace
from typing import Annotated, get_args
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, select, text, func
from psycopg.errors import QueryCanceled
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from .config import settings
from . import models as m, schemas as s, accounting as a, reports, insights, imports, workbook
from .ratelimit import FailureLimiter, SharedFailureLimiter
from . import challenge as pow_check
import os
import secrets as _secrets
from .calendar import calendar_info, calendar_range, today
from .security import password_hash, verify_password, authenticated, new_session, require, OPERATIONS, FINANCE, READ_COSTS, can_read_document
from .pdf import invoice_pdf
from . import scope as sc
from . import products as pr
from .admin import create_company, CompanyExists
from .mailer import send_email, check_mail_settings

logger = logging.getLogger("hisaab")


def csv_safe(value):
    """Stop spreadsheet formula injection without turning negative numbers into text."""
    text_value = str(value)
    if not text_value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return value
    try:
        Decimal(text_value)
        return value
    except ArithmeticError:
        return "'" + text_value


# Headers for the app's pages. vercel.json sends the same ones on the live site, where Vercel serves
# the pages itself; tests/test_hardening.py keeps the two copies identical. The sha256 is the theme
# script inside index.html: change that script and its hash must change with it.
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'sha256-5cLIEbuCoadmOwBTRIqt0Q+EZhW0INna3mOzKxiOLGI='; style-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


def allowed_origins(base_url):
    """This server, the configured public address, and the Vite dev server only for a local install."""
    origins = {base_url.rstrip("/"), settings.app_url.rstrip("/")}
    if settings.app_url.startswith(("http://127.0.0.1", "http://localhost")):
        origins |= {"http://127.0.0.1:5188", "http://localhost:5188"}
    return origins


def create_app(database_url=None, testing=False, registration_enabled=None, statement_timeout_seconds=None):
    engine, factory = m.database(database_url or settings.database_url, settings.statement_timeout_seconds if statement_timeout_seconds is None else statement_timeout_seconds)
    registration_open = settings.registration_enabled if registration_enabled is None else registration_enabled

    @asynccontextmanager
    async def lifespan(app):
        if testing:
            m.Base.metadata.create_all(engine)
            from .db_guards import install_guards
            with engine.begin() as connection:
                install_guards(connection)
        if settings.tax_billing_enabled:
            raise RuntimeError("Live tax billing is not released. A verified IRD/CBMS adapter and compliance acceptance are required before enabling it.")
        if not testing and settings.demo_mode:
            from .seed import seed_demo
            with factory.begin() as db:
                seed_demo(db)
        yield
        engine.dispose()

    app = FastAPI(title="Hisaab Accounting API", version="0.1.0", lifespan=lifespan, description="Tenant-scoped accounting API. Posting requires an Idempotency-Key. Monetary values are decimal strings.")
    app.state.engine, app.state.session_factory = engine, factory
    app.state.testing = testing
    app.state.outbox = [] if testing else None  # tests read sent emails here
    if not testing:
        check_mail_settings()

    @app.middleware("http")
    async def guard_requests(request: Request, call_next):
        started, request_id = time.monotonic(), secrets.token_hex(8)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin not in allowed_origins(str(request.base_url)) or request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Cross-origin writes are not allowed"}, status_code=403)
            if int(request.headers.get("content-length", "0") or 0) > 2_500_000:
                return JSONResponse({"detail": "Request is too large"}, status_code=413)
        response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")  # an inline PDF allows the app's own print frame
        response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Request-ID": request_id, "Cache-Control": "no-store" if request.url.path.startswith("/api") else "no-cache"})
        if not request.url.path.startswith("/api"):
            response.headers.update(PAGE_HEADERS)
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if response.status_code >= 400:
            logger.warning("request_failed method=%s path=%s status=%s request_id=%s elapsed_ms=%d", request.method, request.url.path, response.status_code, request_id, (time.monotonic()-started)*1000)
        return response

    def pdf_headers(filename, inline):
        headers = {"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{filename}"'}
        if inline:  # Print (A4) and Job ticket load the PDF in a hidden frame on the app's own page.
            headers |= {"X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": "frame-ancestors 'self'"}
        return headers

    @app.exception_handler(IntegrityError)
    async def integrity_error(request, exc):
        return JSONResponse({"detail": "A conflicting record already exists. Refresh and check for duplicates."}, status_code=409)

    @app.exception_handler(OperationalError)
    async def database_error(request, exc):
        if isinstance(exc.orig, QueryCanceled):
            return JSONResponse({"detail": "This took too long and was stopped. Nothing was saved. Try again, or choose a shorter date range."}, status_code=503)
        raise exc

    def db_session(request: Request):
        with factory() as db:
            try:
                # A dashboard contains several queries; all must observe the same
                # committed posting snapshot while another user is doing business.
                if engine.dialect.name == "postgresql" and request.method == "GET":
                    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    DB = Annotated[Session, Depends(db_session, scope="function")]

    def current_user(request: Request, db: DB):
        return authenticated(db, request.cookies.get("hisaab_session"))

    USER = Annotated[m.User, Depends(current_user)]

    def finance(user: USER):
        require(user, READ_COSTS)
        return user

    FIN = Annotated[m.User, Depends(finance)]

    def warehouse_param(user: USER, db: DB, warehouse: str = ""):
        """?warehouse=<id> narrows a screen to one warehouse; staff are always held to their own."""
        return sc.scope(user, warehouse, db)

    WAREHOUSE = Annotated[str | None, Depends(warehouse_param)]

    # Only failures count, so a busy office sharing one address is never locked out by
    # its own successful sign-ins. Behind the proxy, request.client is the real client
    # address (uvicorn applies X-Forwarded-For from FORWARDED_ALLOW_IPS peers).
    on_vercel = bool(os.environ.get("VERCEL")) and not testing
    shared = (settings.shared_rate_limits or on_vercel) and not testing
    limit = (lambda name, n: SharedFailureLimiter(factory, name, n)) if shared else (lambda name, n: FailureLimiter(n))
    limits = app.state.limits = {
        "ip": limit("ip", 30),            # failed sign-ins from one address
        "account": limit("account", 10),  # failed sign-ins for one email, from anywhere
        "register": limit("register", 10),  # every registration attempt from one address
        "password": limit("password", 10),  # wrong current passwords for one signed-in user
        "reset_ip": limit("reset_ip", 10),  # every reset-link request from one address
        "reset_account": limit("reset_account", 3),  # every reset-link request for one email, existing or not
        "reset_token": limit("reset_token", 20),  # invalid or expired reset tokens from one address
    }
    challenge_on = settings.auth_challenge and not testing
    challenge_secret = settings.auth_challenge_secret or _secrets.token_hex(32)
    app.state.challenge = {"enabled": challenge_on, "secret": challenge_secret}

    def client_ip(request):
        # Vercel's edge sets x-real-ip itself and overwrites anything the client sent.
        if on_vercel and request.headers.get("x-real-ip"):
            return request.headers["x-real-ip"]
        return request.client.host if request.client else "unknown"

    def challenge_bits(ip):
        return pow_check.HARD_BITS if limits["ip"].count(ip) >= 5 or limits["reset_ip"].count(ip) >= 5 else pow_check.BASE_BITS

    def require_human(request, ip):
        state = app.state.challenge
        if not state["enabled"]:
            return
        proof = request.headers.get("x-hisaab-proof", "")
        if not pow_check.verify(state["secret"], proof, challenge_bits(ip), factory):
            raise HTTPException(428, "Security check expired. Try again.")

    def refuse_if_blocked(*checks):
        for kind, key in checks:
            if limits[kind].blocked(key):
                raise HTTPException(429, "Too many attempts. Try again in 15 minutes.", headers={"Retry-After": str(limits[kind].retry_after())})

    def session_cookie(response, token):
        response.set_cookie("hisaab_session", token, max_age=settings.session_hours * 3600, httponly=True, secure=settings.cookie_secure and not testing, samesite="strict", path="/")

    def user_info(db, user):
        company = db.get(m.Tenant, user.tenant_id)
        permitted = OPERATIONS[user.role]
        kinds = [kind for kind in get_args(s.Kind) if permitted is None or kind in permitted]
        return {"document_kinds": kinds, "id": user.id, "name": user.name, "email": user.email, "role": user.role, "tenant_id": user.tenant_id, "company": {"id": company.id, "name": company.name, "pan": company.pan, "address": company.address, "phone": company.phone, "email": company.email, "invoice_note": company.invoice_note, "vat_registered": company.vat_registered, "locked_through": str(company.locked_through) if company.locked_through else None, "demo": company.demo, "advanced_accounting": company.advanced_accounting, "units": company.units or pr.DEFAULT_UNITS, "default_unit": company.default_unit}, "tax_billing_enabled": settings.tax_billing_enabled and company.vat_registered and not company.demo, "today": str(today()), "calendar": calendar_info(str(today())), "warehouse_id": sc.assigned(user), "warehouses": sc.warehouse_list(db, user.tenant_id), "warehouse_notice": sc.backfill_notice(db, user)}

    @app.get("/api/v1/health")
    def health(db: DB):
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ready", "version": "0.1.0", "tax_billing_enabled": settings.tax_billing_enabled}

    @app.get("/api/v1/auth/options")
    def auth_options():
        return {"registration_enabled": registration_open, "demo_mode": settings.demo_mode}

    @app.post("/api/v1/auth/register", status_code=201)
    def register(data: s.Register, request: Request, response: Response, db: DB):
        if not registration_open:
            raise HTTPException(403, "New workspaces are created by your administrator. Ask them for an account.")
        refuse_if_blocked(("register", client_ip(request)))
        require_human(request, client_ip(request))
        limits["register"].fail(client_ip(request))
        try:
            user = create_company(db, data)
        except CompanyExists:
            raise HTTPException(409, "A conflicting record already exists. Refresh and check for duplicates.")
        session_cookie(response, new_session(db, user, settings.session_hours))
        return user_info(db, user)

    @app.get("/api/v1/auth/challenge")
    def auth_challenge(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        if not app.state.challenge["enabled"]:
            return {"challenge": "", "bits": 0, "expires_in": 0}
        return pow_check.issue(app.state.challenge["secret"], challenge_bits(client_ip(request)))

    @app.post("/api/v1/auth/login")
    def login(data: s.Login, request: Request, response: Response, db: DB):
        ip, account = client_ip(request), data.email.lower()
        refuse_if_blocked(("ip", ip), ("account", account))
        require_human(request, ip)
        user = db.scalar(select(m.User).where(m.User.email == account, m.User.active == True))
        valid = verify_password(data.password, user.password_hash) if user else verify_password(data.password, "scrypt$missing$" + "0" * 128)
        if not user or not valid:
            limits["ip"].fail(ip)
            limits["account"].fail(account)
            raise HTTPException(401, "Email or password is incorrect")
        limits["account"].clear(account)
        session_cookie(response, new_session(db, user, settings.session_hours))
        return user_info(db, user)

    @app.post("/api/v1/auth/logout")
    def logout(request: Request, response: Response, db: DB):
        token = request.cookies.get("hisaab_session")
        if token:
            auth = db.get(m.AuthSession, hashlib.sha256(token.encode()).hexdigest())
            if auth:
                db.delete(auth)
        response.delete_cookie("hisaab_session", path="/")
        return {"signed_out": True}

    # Password reset by email. The request answers the same way whether or not the
    # email has an account, and the email is sent after the response, so neither the
    # message nor the timing tells anyone which addresses are registered.

    def reset_lookup(db, token):
        record = db.get(m.PasswordResetToken, hashlib.sha256(token.encode()).hexdigest())
        if record and record.expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc):
            user = db.get(m.User, record.user_id)
            if user and user.active:
                return record, user
        return None, None

    def invalid_reset(request):
        limits["reset_token"].fail(client_ip(request))
        return HTTPException(400, "This reset link has expired or was already used. Request a new link.")

    @app.post("/api/v1/auth/password-reset", status_code=202)
    def request_password_reset(data: s.ResetRequest, request: Request, tasks: BackgroundTasks, db: DB):
        ip, account = client_ip(request), data.email.strip().lower()
        refuse_if_blocked(("reset_ip", ip), ("reset_account", account))
        require_human(request, ip)
        limits["reset_ip"].fail(ip)
        limits["reset_account"].fail(account)
        user = db.scalar(select(m.User).where(m.User.email == account, m.User.active == True))
        if user:
            # A new link replaces any earlier one, so only the latest email works.
            db.execute(delete(m.PasswordResetToken).where(m.PasswordResetToken.user_id == user.id))
            token = secrets.token_urlsafe(32)
            minutes = settings.password_reset_minutes
            db.add(m.PasswordResetToken(token_hash=hashlib.sha256(token.encode()).hexdigest(), user_id=user.id, expires_at=datetime.now(timezone.utc) + timedelta(minutes=minutes)))
            # The token travels in the URL fragment, which browsers never send to a server or in a Referer.
            link = f"{settings.app_url.rstrip('/')}/reset-password#token={token}"
            body = (f"Hello {user.name},\n\nWe received a request to reset the password for your Hisaab account ({user.email}).\n\n"
                    f"Choose a new password here. The link works once, for {minutes} minutes:\n{link}\n\n"
                    "If you didn't ask for this, ignore this email. Your password stays the same.\n\nHisaab")
            tasks.add_task(send_email, user.email, "Reset your Hisaab password", body, app.state.outbox)
        return {"detail": "If an account uses that email, a reset link is on its way.", "minutes": settings.password_reset_minutes}

    @app.post("/api/v1/auth/password-reset/check")
    def check_password_reset(data: s.ResetToken, request: Request, db: DB):
        refuse_if_blocked(("reset_token", client_ip(request)))
        record, user = reset_lookup(db, data.token)
        if not record:
            raise invalid_reset(request)
        return {"email": user.email}

    @app.post("/api/v1/auth/password-reset/confirm")
    def confirm_password_reset(data: s.ResetConfirm, request: Request, tasks: BackgroundTasks, db: DB):
        refuse_if_blocked(("reset_token", client_ip(request)))
        record, user = reset_lookup(db, data.token)
        if not record:
            raise invalid_reset(request)
        # Claim the token by deleting it; of two simultaneous submissions only one deletes a row.
        claimed = db.execute(delete(m.PasswordResetToken).where(m.PasswordResetToken.token_hash == record.token_hash)).rowcount
        if claimed != 1:
            raise invalid_reset(request)
        db.execute(delete(m.PasswordResetToken).where(m.PasswordResetToken.user_id == user.id))
        user.password_hash = password_hash(data.password)
        end_sessions(db, user.id)
        a.audit(db, user, "user.password_reset_by_email", user.id)
        limits["account"].clear(user.email)
        when = datetime.now(timezone(timedelta(hours=5, minutes=45))).strftime("%d %b %Y at %H:%M")
        body = (f"Hello {user.name},\n\nThe password for your Hisaab account ({user.email}) was changed on {when}, Nepal time. "
                "You've been signed out on every device.\n\n"
                "If you didn't make this change, contact your company's Owner or Hisaab support straight away.\n\nHisaab")
        tasks.add_task(send_email, user.email, "Your Hisaab password was changed", body, app.state.outbox)
        return {"email": user.email, "signed_out": True}

    @app.get("/api/v1/me")
    def me(db: DB, user: USER):
        return user_info(db, user)

    @app.put("/api/v1/company")
    def company(data: s.CompanyIn, db: DB, user: USER):
        require(user, {"Owner"})
        tenant = a.tenant_lock(db, user.tenant_id)
        for k, v in data.model_dump().items():
            setattr(tenant, k, v)
        a.audit(db, user, "company.updated", tenant.id)
        return user_info(db, user)

    # Kept apart from PUT /company: that form rewrites every company field and would reset this choice.
    @app.put("/api/v1/company/accounting-style")
    def accounting_style(data: s.AccountingStyleIn, db: DB, user: USER):
        require(user, {"Owner"})
        tenant = a.tenant_lock(db, user.tenant_id)
        tenant.advanced_accounting = data.advanced
        a.audit(db, user, "company.accounting_style", tenant.id)
        return user_info(db, user)

    # Kept apart from PUT /company for the same reason as the accounting style.
    @app.put("/api/v1/company/units")
    def company_units(data: s.UnitsIn, db: DB, user: USER):
        require(user, {"Owner"})
        tenant = a.tenant_lock(db, user.tenant_id)
        default = " ".join(data.default_unit.split())
        kept = pr.clean_units(data.units, default)
        pr.check_removals(db, tenant.id, kept)
        tenant.units, tenant.default_unit = kept, default
        a.audit(db, user, "company.units", tenant.id, {"units": kept, "default_unit": default})
        return user_info(db, user)

    @app.post("/api/v1/company/warehouse-notice/dismiss")
    def dismiss_warehouse_notice(db: DB, user: USER):
        require(user, {"Owner"})
        if sc.backfill_notice(db, user):
            a.audit(db, user, "warehouse.backfill_dismissed", user.tenant_id)
        return user_info(db, user)

    @app.get("/api/v1/users")
    def users(db: DB, user: USER):
        require(user, {"Owner"})
        return [{"id": x.id, "name": x.name, "email": x.email, "role": x.role, "active": x.active, "warehouse_id": x.warehouse_id} for x in db.scalars(select(m.User).where(m.User.tenant_id == user.tenant_id))]

    @app.post("/api/v1/users", status_code=201)
    def add_user(data: s.UserIn, db: DB, user: USER):
        require(user, {"Owner"})
        # Works in only means something for staff; Owner and Accountant always see every warehouse.
        works_in = sc.assignable(db, user.tenant_id, data.warehouse_id) if data.role in sc.STAFF else None
        new = m.User(tenant_id=user.tenant_id, name=data.name, email=data.email.lower(), password_hash=password_hash(data.password), role=data.role, warehouse_id=works_in)
        db.add(new)
        db.flush()
        a.audit(db, user, "user.created", new.id, {"role": new.role, **({"warehouse_id": works_in} if works_in else {})})
        return {"id": new.id, "name": new.name, "email": new.email, "role": new.role, "warehouse_id": new.warehouse_id}

    def end_sessions(db, user_id, keep=None):
        query = delete(m.AuthSession).where(m.AuthSession.user_id == user_id)
        if keep:
            query = query.where(m.AuthSession.token_hash != hashlib.sha256(keep.encode()).hexdigest())
        db.execute(query)

    def team_member(db, owner, user_id):
        # Serialize team changes per company so two Owners cannot remove each other at once.
        a.tenant_lock(db, owner.tenant_id)
        db.refresh(owner)
        require(owner, {"Owner"})
        if not owner.active:
            raise HTTPException(401, "This account is inactive")
        if user_id == owner.id:
            raise HTTPException(409, "You cannot change your own access here. Use My account for your password, or ask another Owner.")
        return a.owned(db, m.User, user_id, owner.tenant_id)

    @app.patch("/api/v1/users/{user_id}")
    def update_user(user_id: str, data: s.UserUpdate, db: DB, user: USER):
        require(user, {"Owner"})
        member = team_member(db, user, user_id)
        changes = {}
        if data.role is not None and data.role != member.role:
            changes["role"] = [member.role, data.role]
            member.role = data.role
        if data.active is not None and data.active != member.active:
            changes["active"] = [member.active, data.active]
            member.active = data.active
            if not data.active:
                end_sessions(db, member.id)
        if "warehouse_id" in data.model_fields_set and data.warehouse_id != member.warehouse_id:
            changes["warehouse_id"] = [member.warehouse_id, sc.assignable(db, user.tenant_id, data.warehouse_id)]
            member.warehouse_id = data.warehouse_id
        if member.role not in sc.STAFF and member.warehouse_id:
            # Owner and Accountant see every warehouse; a leftover assignment would only mislead.
            changes["warehouse_id"] = [member.warehouse_id, None]
            member.warehouse_id = None
        if changes:
            db.flush()
            owners = db.scalar(select(func.count()).select_from(m.User).where(m.User.tenant_id == user.tenant_id, m.User.role == "Owner", m.User.active == True))
            if not owners:
                raise HTTPException(409, "The company needs at least one active Owner")
            a.audit(db, user, "user.updated", member.id, changes)
        return {"id": member.id, "name": member.name, "email": member.email, "role": member.role, "active": member.active, "warehouse_id": member.warehouse_id}

    @app.post("/api/v1/users/{user_id}/password")
    def reset_password(user_id: str, data: s.PasswordReset, db: DB, user: USER):
        require(user, {"Owner"})
        member = team_member(db, user, user_id)
        member.password_hash = password_hash(data.password)
        end_sessions(db, member.id)
        a.audit(db, user, "user.password_reset", member.id)
        return {"id": member.id, "signed_out": True}

    @app.post("/api/v1/me/password")
    def change_password(data: s.PasswordChange, request: Request, db: DB, user: USER):
        refuse_if_blocked(("password", user.id))
        if not verify_password(data.current_password, user.password_hash):
            limits["password"].fail(user.id)
            raise HTTPException(400, "Your current password is incorrect")
        limits["password"].clear(user.id)
        if data.new_password == data.current_password:
            raise HTTPException(400, "Choose a new password that differs from the current one")
        user.password_hash = password_hash(data.new_password)
        end_sessions(db, user.id, keep=request.cookies.get("hisaab_session"))
        a.audit(db, user, "user.password_changed", user.id)
        return {"changed": True}

    @app.get("/api/v1/contacts")
    def contacts(db: DB, user: USER, warehouse: WAREHOUSE):
        result = []
        # Scoped to a warehouse, a balance is what the contact owes (or is owed by) that warehouse.
        owed = reports.contact_balances(db, user.tenant_id, warehouse_id=warehouse) if user.role != "Warehouse" else {}
        for row in db.scalars(select(m.Contact).where(m.Contact.tenant_id == user.tenant_id).order_by(m.Contact.name)):
            if user.role == "Sales" and row.kind == "supplier":
                continue
            value = {"id": row.id, **{key: getattr(row, key) for key in s.ContactIn.model_fields}}
            if user.role != "Warehouse":
                value["balance"] = str(owed.get(row.id, a.money(a.ZERO)))
            result.append(value)
        return result

    @app.post("/api/v1/contacts", status_code=201)
    def add_contact(data: s.ContactIn, db: DB, user: USER):
        require(user, {"Owner", "Accountant", "Sales"})
        if user.role == "Sales" and data.kind != "customer":
            raise HTTPException(403, "Sales staff may create customer contacts only")
        row = m.Contact(tenant_id=user.tenant_id, **data.model_dump())
        db.add(row)
        db.flush()
        a.audit(db, user, "contact.created", row.id)
        return {"id": row.id, **data.model_dump(mode="json")}

    WALK_IN = "Walk-in customer"

    @app.post("/api/v1/contacts/walk-in")
    def walk_in_contact(db: DB, user: USER):
        """The shared customer for counter sales where the buyer gives no name. Created on first use."""
        require(user, {"Owner", "Accountant", "Sales"})
        row = db.scalar(select(m.Contact).where(m.Contact.tenant_id == user.tenant_id, m.Contact.name == WALK_IN, m.Contact.kind == "customer"))
        if row is None:
            row = m.Contact(tenant_id=user.tenant_id, name=WALK_IN, kind="customer", credit_days=0)
            db.add(row)
            db.flush()
            a.audit(db, user, "contact.created", row.id)
            db.commit()
        return {"id": row.id, "name": row.name, "kind": row.kind, "pan": row.pan, "phone": row.phone, "email": row.email, "address": row.address, "credit_days": row.credit_days}

    @app.get("/api/v1/contacts/{contact_id}/statement")
    def statement(contact_id: str, db: DB, user: USER, warehouse: WAREHOUSE):
        require(user, READ_COSTS | {"Sales"})
        contact = a.owned(db, m.Contact, contact_id, user.tenant_id)
        if user.role == "Sales" and contact.kind != "customer":
            raise HTTPException(403, "Supplier statements are restricted")
        doc_query = select(m.Document).where(m.Document.tenant_id == user.tenant_id, m.Document.contact_id == contact.id)
        docs = db.scalars((doc_query.where(sc.document_filter(warehouse)) if warehouse else doc_query).order_by(m.Document.date.desc(), m.Document.created_at.desc())).all()
        # Money received or paid that isn't yet set against an invoice. Refunds and reversed payments don't count.
        payments = [doc for doc in docs if doc.status == "posted" and doc.kind in {"receipt", "payment"} and not doc.payload.get("refund")]
        unallocated = a.ZERO
        if payments:
            ids = [doc.id for doc in payments]
            used = dict(db.execute(select(m.Allocation.payment_id, func.sum(m.Allocation.amount)).where(m.Allocation.tenant_id == user.tenant_id, m.Allocation.payment_id.in_(ids)).group_by(m.Allocation.payment_id)).all())
            reversed_ids = set(db.scalars(a.reversal_query(user.tenant_id).where(m.Document.reference_id.in_(ids))))
            unallocated = sum((doc.total - Decimal(str(used.get(doc.id, 0))) for doc in payments if doc.id not in reversed_ids), a.ZERO)
        running, history = a.ZERO, []
        line_query = select(m.LedgerLine, m.Journal).join(m.Journal, m.LedgerLine.journal_id == m.Journal.id).where(m.LedgerLine.tenant_id == user.tenant_id, m.LedgerLine.contact_id == contact.id)
        if warehouse:
            line_query = line_query.where(m.LedgerLine.warehouse_id == warehouse)
        rows = db.execute(line_query.order_by(m.Journal.date, m.Journal.id)).all()
        for line, journal in rows:
            running += (line.credit - line.debit) if line.account == "2000" else (line.debit - line.credit)
            history.append({"date": str(journal.date), "description": journal.description, "debit": str(line.debit), "credit": str(line.credit), "balance": str(a.money(running)), "document_id": journal.document_id})
        invoices = [doc for doc in docs if doc.status == "posted" and doc.kind == ("purchase_bill" if contact.kind == "supplier" else "sale")]
        owed = a.outstanding_many(db, user.tenant_id, invoices)
        today_ = today()
        aging = []
        for doc in sorted(invoices, key=lambda x: x.due_date or x.date):
            if owed[doc.id] <= 0:
                continue
            overdue = max(0, (today_ - (doc.due_date or doc.date)).days)
            bucket = "current" if not overdue else "1–30" if overdue <= 30 else "31–60" if overdue <= 60 else "61–90" if overdue <= 90 else "90+"
            aging.append({"id": doc.id, "number": doc.number, "contact_id": contact.id, "contact_name": contact.name, "date": str(doc.date), "due_date": str(doc.due_date or doc.date), "amount": str(owed[doc.id]), "days_overdue": overdue, "bucket": bucket, "href": f"/documents/{doc.id}"})
        return {"contact": {"id": contact.id, **{key: getattr(contact, key) for key in s.ContactIn.model_fields}}, "balance": str(a.money(running)), "unallocated": str(a.money(unallocated)), "documents": a.serialize_docs(db, docs, user), "ledger": history, "aging": aging}

    @app.get("/api/v1/products")
    def products(db: DB, user: USER):
        return [{"id": x.id, **{key: str(getattr(x, key)) if isinstance(getattr(x, key), Decimal) else getattr(x, key) for key in s.ProductIn.model_fields}} for x in db.scalars(select(m.Product).where(m.Product.tenant_id == user.tenant_id).order_by(m.Product.name))]

    @app.get("/api/v1/products/next-sku")
    def product_next_sku(db: DB, user: USER, category: str = Query("General", max_length=80)):
        require(user, FINANCE | {"Warehouse"})
        return {"sku": pr.next_sku(db, user.tenant_id, pr.match_category(db, user.tenant_id, category))}

    @app.post("/api/v1/products", status_code=201)
    def add_product(data: s.ProductIn, db: DB, user: USER):
        require(user, FINANCE | {"Warehouse"})
        # Locked so two products saved together cannot be given the same generated SKU.
        pr.prepare(db, a.tenant_lock(db, user.tenant_id), data)
        if db.scalar(select(m.Product.id).where(m.Product.tenant_id == user.tenant_id, m.Product.sku == data.sku)):
            raise HTTPException(409, "Another product already uses this SKU")
        row = m.Product(tenant_id=user.tenant_id, **data.columns())
        db.add(row)
        db.flush()
        a.audit(db, user, "product.created", row.id)
        return {"id": row.id, **data.model_dump(mode="json")}

    @app.put("/api/v1/products/{product_id}")
    def update_product(product_id: str, data: s.ProductIn, db: DB, user: USER):
        require(user, FINANCE | {"Warehouse"})
        row = a.owned(db, m.Product, product_id, user.tenant_id)
        pr.prepare(db, a.tenant_lock(db, user.tenant_id), data, product_id=row.id)
        if row.track_stock and not data.track_stock:
            held = db.scalar(select(func.coalesce(func.sum(m.Stock.quantity), 0)).where(m.Stock.tenant_id == user.tenant_id, m.Stock.product_id == row.id))
            if held and Decimal(held) != 0:
                raise HTTPException(422, "This product still has stock. Sell, return or adjust it to zero before making it a service.")
        if data.sku != row.sku and db.scalar(select(m.Product.id).where(m.Product.tenant_id == user.tenant_id, m.Product.sku == data.sku)):
            raise HTTPException(409, "Another product already uses this SKU")
        for key, value in data.columns().items():
            setattr(row, key, value)
        db.flush()
        a.audit(db, user, "product.updated", row.id)
        return {"id": row.id, **data.model_dump(mode="json")}

    @app.get("/api/v1/warehouses")
    def warehouses(db: DB, user: USER):
        return [{"id": x.id, "name": x.name, "branch": x.branch} for x in db.scalars(select(m.Warehouse).where(m.Warehouse.tenant_id == user.tenant_id).order_by(m.Warehouse.name))]

    @app.post("/api/v1/warehouses", status_code=201)
    def add_warehouse(data: s.WarehouseIn, db: DB, user: USER):
        require(user, FINANCE)
        a.tenant_lock(db, user.tenant_id)
        data.name = " ".join(data.name.split())
        key = data.name.lower()
        for existing in db.scalars(select(m.Warehouse.name).where(m.Warehouse.tenant_id == user.tenant_id)):
            if " ".join(existing.split()).lower() == key:
                raise HTTPException(409, f"A warehouse called “{existing}” already exists. Use a different name.")
        row = m.Warehouse(tenant_id=user.tenant_id, **data.model_dump())
        db.add(row)
        db.flush()
        a.audit(db, user, "warehouse.created", row.id)
        return {"id": row.id, **data.model_dump()}

    @app.get("/api/v1/stock")
    def stock(db: DB, user: USER, warehouse: WAREHOUSE):
        query = select(m.Stock, m.Product, m.Warehouse).join(m.Product, m.Stock.product_id == m.Product.id).join(m.Warehouse, m.Stock.warehouse_id == m.Warehouse.id).where(m.Stock.tenant_id == user.tenant_id, m.Product.tenant_id == user.tenant_id, m.Warehouse.tenant_id == user.tenant_id)
        rows = db.execute(query.where(m.Stock.warehouse_id == warehouse) if warehouse else query).all()
        result = []
        for st, product, warehouse in rows:
            value = {"id": st.id, "product_id": product.id, "name": product.name, "sku": product.sku, "category": product.category, "unit": product.unit, "warehouse_id": warehouse.id, "warehouse": warehouse.name, "branch": warehouse.branch, "quantity": str(st.quantity), "reorder_level": str(product.reorder_level), "low_stock": st.quantity <= product.reorder_level and product.reorder_level > 0, "sale_price": str(product.sale_price)}
            if user.role in READ_COSTS:
                value.update({"value": str(a.money(st.value)), "average_cost": str((st.value / st.quantity).quantize(Decimal("0.000001"))) if st.quantity else "0"})
            result.append(value)
        return result

    @app.get("/api/v1/stock/movements")
    def stock_movements(db: DB, user: USER, warehouse: WAREHOUSE, product_id: str | None = None):
        query = select(m.StockMovement).where(m.StockMovement.tenant_id == user.tenant_id)
        if warehouse:
            query = query.where(m.StockMovement.warehouse_id == warehouse)
        if product_id:
            a.owned(db, m.Product, product_id, user.tenant_id)
            query = query.where(m.StockMovement.product_id == product_id)
        return [{"id": x.id, "document_id": x.document_id, "product_id": x.product_id, "warehouse_id": x.warehouse_id, "date": str(x.date), "quantity": str(x.quantity), **({"value": str(x.value)} if user.role in READ_COSTS else {})} for x in db.scalars(query.order_by(m.StockMovement.date.desc()).limit(1000))]

    @app.get("/api/v1/documents", response_model=list[s.DocumentOut])
    def documents(db: DB, user: USER, warehouse: WAREHOUSE, kind: str | None = None, contact_id: str | None = None, limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
        query = select(m.Document).where(m.Document.tenant_id == user.tenant_id)
        if warehouse:
            query = query.where(sc.document_filter(warehouse))
        if kind:
            query = query.where(m.Document.kind.in_(kind.split(",")))
        if contact_id:
            a.owned(db, m.Contact, contact_id, user.tenant_id)
            query = query.where(m.Document.contact_id == contact_id)
        return a.serialize_docs(db, db.scalars(query.order_by(m.Document.date.desc(), m.Document.created_at.desc()).offset(offset).limit(limit)).all(), user)

    @app.post("/api/v1/documents", status_code=201, response_model=s.DocumentOut)
    def add_document(data: s.DocumentIn, db: DB, user: USER):
        sc.check_input(db, user, data)
        return a.serialize_doc(db, a.create_document(db, user, data, settings.tax_billing_enabled), user)

    @app.get("/api/v1/documents/{doc_id}", response_model=s.DocumentOut)
    def document(doc_id: str, db: DB, user: USER):
        return a.serialize_doc(db, sc.readable(db, user, doc_id), user)

    @app.patch("/api/v1/documents/{doc_id}", response_model=s.DocumentOut)
    def edit_document(doc_id: str, data: dict, db: DB, user: USER, if_match: str = Header(default="")):
        a.tenant_lock(db, user.tenant_id)
        doc = sc.workable(db, user, doc_id)
        a.allow_document(user, doc.kind)
        if doc.status != "draft":
            raise HTTPException(409, "Posted records cannot be edited. Create a linked correction.")
        if if_match != str(doc.version):
            raise HTTPException(412, "This draft changed. Reload before saving.")
        if "kind" in data and data["kind"] != doc.kind:
            raise HTTPException(422, "A draft's transaction type cannot change")
        try:
            value = s.DocumentIn.model_validate({**doc.payload, **data})
        except Exception as exc:
            raise HTTPException(422, "Draft changes are invalid") from exc
        sc.check_input(db, user, value)
        a.validate_refs(db, user, value)
        a.check_vat(db.get(m.Tenant, user.tenant_id), value, settings.tax_billing_enabled)
        for key in ["date", "due_date", "contact_id", "warehouse_id", "reference_id"]:
            setattr(doc, key, getattr(value, key))
        doc.payload = value.model_dump(mode="json")
        doc.version += 1
        a.audit(db, user, "draft.updated", doc.id)
        return a.serialize_doc(db, doc, user)

    @app.post("/api/v1/documents/{doc_id}/post", response_model=s.DocumentOut)
    def post_document(doc_id: str, db: DB, user: USER, idempotency_key: str = Header(default="")):
        a.tenant_lock(db, user.tenant_id)
        draft = sc.workable(db, user, doc_id)
        if sc.assigned(user) and draft.status == "draft":
            sc.check_input(db, user, s.DocumentIn.model_validate(draft.payload))
        done = a.post_document(db, user, doc_id, idempotency_key, settings.tax_billing_enabled)
        if not sc.visible(user, done):
            # Posting settled it into another warehouse's books; not this person's to record.
            raise HTTPException(404, "Record was not found in your company")
        return a.serialize_doc(db, done, user)

    @app.post("/api/v1/documents/{doc_id}/reverse", response_model=s.DocumentOut)
    def reverse_payment(doc_id: str, db: DB, user: USER, idempotency_key: str = Header(default="")):
        """Undo a posted receipt or payment (a bounced cheque, a payment entered twice). Posts a linked
        reversal journal dated today; any invoice the payment settled becomes due again."""
        a.tenant_lock(db, user.tenant_id)
        original = sc.workable(db, user, doc_id)
        prior = db.scalar(select(m.Idempotency).where(m.Idempotency.tenant_id == user.tenant_id, m.Idempotency.key == idempotency_key)) if idempotency_key else None
        if prior:
            done = a.owned(db, m.Document, prior.result_id, user.tenant_id)
            if done.reference_id != original.id:
                raise HTTPException(409, "This idempotency key belongs to a different operation")
            return a.serialize_doc(db, done, user)
        if original.kind not in {"receipt", "payment"} or original.status != "posted":
            raise HTTPException(422, "Only a posted receipt or payment can be reversed here")
        if a.reversal_of(db, original):
            raise HTTPException(409, "This has already been reversed")
        journal = db.scalar(select(m.Journal).where(m.Journal.tenant_id == user.tenant_id, m.Journal.document_id == original.id))
        lines = db.scalars(select(m.LedgerLine).where(m.LedgerLine.tenant_id == user.tenant_id, m.LedgerLine.journal_id == journal.id)).all()
        data = s.DocumentIn(kind="journal", date=today(), reference_id=original.id, notes=f"Reversal of {original.number}",
                            entries=[s.Entry(account=x.account, debit=x.credit, credit=x.debit, contact_id=x.contact_id) for x in lines])
        draft = a.create_document(db, user, data, settings.tax_billing_enabled)
        db.flush()
        return a.serialize_doc(db, a.post_document(db, user, draft.id, idempotency_key, settings.tax_billing_enabled), user)

    @app.post("/api/v1/payments/{doc_id}/allocate")
    def allocate_payment(doc_id: str, data: s.AllocateIn, db: DB, user: USER):
        require(user, FINANCE | {"Sales"})
        a.tenant_lock(db, user.tenant_id)
        payment = sc.workable(db, user, doc_id)
        for item in data.allocations:
            sc.readable(db, user, item.document_id)
        a.allow_document(user, payment.kind)
        if payment.kind not in {"receipt", "payment"} or payment.status != "posted":
            raise HTTPException(422, "Select a posted payment or receipt")
        a.allocate(db, user, payment, data.allocations)
        a.audit(db, user, "payment.allocated", payment.id)
        return {"allocated": True}

    @app.put("/api/v1/documents/{doc_id}/job", response_model=s.DocumentOut)
    def set_job(doc_id: str, data: s.JobIn, db: DB, user: USER):
        if user.role == "Viewer":
            raise HTTPException(403, "Viewers cannot change job status")
        doc = sc.workable(db, user, doc_id)
        a.allow_document(user, doc.kind)
        if doc.kind not in {"sale", "quotation"}:
            raise HTTPException(422, "Only sales invoices and quotations can be tracked as jobs")
        if doc.status == "void":
            raise HTTPException(409, "This record was voided")
        doc.job_status, doc.delivery_date = data.status, data.delivery_date if data.status else None
        a.audit(db, user, "job.updated", doc.id)
        return a.serialize_doc(db, doc, user)

    @app.get("/api/v1/documents/{doc_id}/pdf")
    def pdf(doc_id: str, db: DB, user: USER, inline: bool = False):
        doc = sc.readable(db, user, doc_id)
        a.serialize_doc(db, doc, user)
        if user.role == "Warehouse":
            raise HTTPException(403, "Financial PDFs are restricted")
        company = db.get(m.Tenant, user.tenant_id)
        contact = a.owned(db, m.Contact, doc.contact_id, user.tenant_id) if doc.contact_id else None
        filename = (doc.number or doc.id).replace("/", "-") + ".pdf"
        return Response(invoice_pdf(company, doc, contact, a.outstanding(db, doc) if doc.kind in {"sale", "purchase_bill"} and doc.status == "posted" else None), media_type="application/pdf", headers=pdf_headers(filename, inline))

    @app.get("/api/v1/documents/{doc_id}/ticket")
    def job_ticket(doc_id: str, db: DB, user: USER, inline: bool = False):
        """A job ticket for the production floor: items and job details, no prices."""
        doc = sc.readable(db, user, doc_id)
        a.serialize_doc(db, doc, user)
        if doc.kind not in {"sale", "quotation"}:
            raise HTTPException(422, "Job tickets are made from invoices and quotations")
        company = db.get(m.Tenant, user.tenant_id)
        contact = a.owned(db, m.Contact, doc.contact_id, user.tenant_id) if doc.contact_id else None
        # Drafts store product ids only; name and unit come from the product list.
        products = {x.id: x for x in db.scalars(select(m.Product).where(m.Product.tenant_id == user.tenant_id))}
        def readable(line):
            product = products.get(line.get("product_id"))
            if not product or line.get("name"):
                return line
            # A draft line keeps "base" or "pack"; show the product's own unit name.
            unit = product.pack_unit if line.get("unit") == "pack" else product.unit
            return {**line, "name": product.name, "unit": unit}
        lines = [readable(line) for line in doc.payload.get("lines", [])]
        view = SimpleNamespace(**{key: getattr(doc, key) for key in ["kind", "number", "date", "due_date", "delivery_date", "job_status"]}, payload={**doc.payload, "lines": lines})
        filename = "ticket-" + (doc.number or doc.id).replace("/", "-") + ".pdf"
        return Response(invoice_pdf(company, view, contact, ticket=True), media_type="application/pdf", headers=pdf_headers(filename, inline))

    @app.get("/api/v1/accounts")
    def accounts(db: DB, user: FIN):
        advanced = db.get(m.Tenant, user.tenant_id).advanced_accounting
        return [{"code": code, "name": value[0], "type": value[1]} for code, value in a.ACCOUNTS.items() if advanced or code != "1900"]

    @app.get("/api/v1/journals")
    def journals(db: DB, user: FIN, warehouse: WAREHOUSE):
        result = []
        query = select(m.Journal).where(m.Journal.tenant_id == user.tenant_id)
        if warehouse:
            # Only journals with a line in this warehouse's books, and only those lines.
            query = query.where(select(m.LedgerLine.id).where(m.LedgerLine.journal_id == m.Journal.id, m.LedgerLine.warehouse_id == warehouse).exists())
        for journal in db.scalars(query.order_by(m.Journal.date.desc()).limit(1000)):
            line_query = select(m.LedgerLine).where(m.LedgerLine.tenant_id == user.tenant_id, m.LedgerLine.journal_id == journal.id)
            lines = db.scalars(line_query.where(m.LedgerLine.warehouse_id == warehouse) if warehouse else line_query).all()
            result.append({"id": journal.id, "document_id": journal.document_id, "date": str(journal.date), "description": journal.description, "entries": [{"account": x.account, "name": a.ACCOUNTS[x.account][0], "debit": str(x.debit), "credit": str(x.credit), "contact_id": x.contact_id} for x in lines]})
        return result

    def dates(start, end):
        if start and end and start > end:
            raise HTTPException(422, "Start date must not follow end date")

    @app.get("/api/v1/reports/summary")
    def summary(db: DB, user: FIN, warehouse: WAREHOUSE, start: date | None = None, end: date | None = None):
        dates(start, end)
        return reports.summary(db, user.tenant_id, start, end, warehouse_id=warehouse)

    @app.get("/api/v1/reports/trial-balance")
    def trial(db: DB, user: FIN, warehouse: WAREHOUSE, start: date | None = None, end: date | None = None):
        dates(start, end)
        return reports.trial_balance(db, user.tenant_id, end, start, warehouse_id=warehouse)

    @app.get("/api/v1/reports/financial-statements")
    def statements(db: DB, user: FIN, warehouse: WAREHOUSE, start: date | None = None, end: date | None = None):
        dates(start, end)
        return reports.financial_statements(db, user.tenant_id, start, end, warehouse_id=warehouse)

    @app.get("/api/v1/reports/aging")
    def report_aging(db: DB, user: USER, warehouse: WAREHOUSE, kind: str = "sale", end: date | None = None):
        require(user, READ_COSTS | ({"Sales"} if kind == "sale" else set()))
        if kind not in {"sale", "purchase_bill"}:
            raise HTTPException(422, "Choose sale or purchase_bill")
        return reports.aging(db, user.tenant_id, kind, end, warehouse_id=warehouse)

    @app.get("/api/v1/reports/margins")
    def margins(db: DB, user: FIN, warehouse: WAREHOUSE, start: date | None = None, end: date | None = None):
        dates(start, end)
        return reports.product_margins(db, user.tenant_id, start, end, warehouse_id=warehouse)

    @app.get("/api/v1/reports/inventory")
    def valuation(db: DB, user: FIN, warehouse: WAREHOUSE, end: date | None = None):
        return reports.inventory_valuation(db, user.tenant_id, end, warehouse_id=warehouse)

    @app.get("/api/v1/reports/export")
    def export(db: DB, user: FIN, warehouse: WAREHOUSE, kind: str = "trial-balance", start: date | None = None, end: date | None = None):
        dates(start, end)
        if kind == "trial-balance":
            values = reports.trial_balance(db, user.tenant_id, end, warehouse_id=warehouse)
        elif kind in {"receivables", "payables"}:
            values = reports.aging(db, user.tenant_id, "purchase_bill" if kind == "payables" else "sale", end, warehouse_id=warehouse)
        elif kind == "inventory":
            values = reports.inventory_valuation(db, user.tenant_id, end, warehouse_id=warehouse)
        elif kind == "margins":
            values = reports.product_margins(db, user.tenant_id, start, end, warehouse_id=warehouse)
        elif kind in {"profit", "balance", "cashflow"}:
            data = reports.financial_statements(db, user.tenant_id, start, end, warehouse_id=warehouse)
            if kind == "profit":
                values = [{"group": group, **row} for group in ["income", "expenses"] for row in data["profit_loss"][group]] + [{"group": "result", "account": "", "name": "Net profit", "amount": data["profit_loss"]["net_profit"]}]
            elif kind == "balance":
                values = [{"group": group, **row} for group in ["assets", "liabilities", "equity"] for row in data["balance_sheet"][group]] + [{"group": "equity", "account": "", "name": "Accumulated earnings", "amount": data["balance_sheet"]["retained_earnings"]}]
            else:
                values = [{"name": name, "amount": amount} for name, amount in data["cash_flow"].items()]
        else:
            raise HTTPException(422, "Unknown report export")
        content = io.StringIO()
        if values:
            writer = csv.DictWriter(content, fieldnames=values[0].keys())
            writer.writeheader()
            for value in values:
                writer.writerow({k: csv_safe(v) for k, v in value.items()})
        # One warehouse's report says so in its file name, so it is not mistaken for the whole company's.
        name = a.warehouse_names(db, [warehouse]).get(warehouse, "") if warehouse else ""
        full = " ".join("".join(c if c.isprintable() and c not in r'\/:*?"<>|' else " " for c in name).split())
        plain = " ".join("".join(c if c.isascii() and (c.isalnum() or c in " .&-") else " " for c in full).split()) or ("warehouse" if full else "")
        file = lambda label: f"{kind} - {label}.csv" if label else f"{kind}.csv"
        disposition = f'attachment; filename="{file(plain)}"' + (f"; filename*=UTF-8''{quote(file(full))}" if full != plain else "")
        return Response(content.getvalue(), media_type="text/csv", headers={"Content-Disposition": disposition, "Access-Control-Expose-Headers": "Content-Disposition"})

    @app.get("/api/v1/exports/workbook", response_class=Response, responses={200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}}})
    def export_workbook(db: DB, user: USER, warehouse: WAREHOUSE, company: str = ""):
        """Every record and the main reports as one Excel file, for the company's own backups.
        company: the account the browser means to back up. A file kept up to date in the background
        sends it, so it never receives another company's books after someone signs in elsewhere."""
        require(user, FINANCE)
        if company and company != user.tenant_id:
            raise HTTPException(409, "You are now signed in to a different company. Sign in to the company this backup belongs to, then try again.")
        content = workbook.build(db, user.tenant_id, user.name, warehouse_id=warehouse)
        a.audit(db, user, "export.workbook", user.tenant_id, {"bytes": len(content), **({"warehouse_id": warehouse} if warehouse else {})})
        # The company's own name, and the warehouse's for one warehouse's books, so different backups never share a file name.
        names = [db.get(m.Tenant, user.tenant_id).name] + ([db.get(m.Warehouse, warehouse).name] if warehouse else [])
        clean = lambda name, keep, fallback: " ".join("".join(c if keep(c) or c in " .&-" else " " for c in name).split())[:80] or fallback
        fallbacks = ["company", "warehouse"]
        file = "Hisaab backup - {} - " + today().isoformat() + ".xlsx"
        plain = file.format(" - ".join(clean(name, lambda c: c.isascii() and c.isalnum(), fallback) for name, fallback in zip(names, fallbacks)))
        full = file.format(" - ".join(clean(name, lambda c: c.isprintable() and c not in r'\/:*?"<>|', fallback) for name, fallback in zip(names, fallbacks)))
        disposition = f'attachment; filename="{plain}"' + (f"; filename*=UTF-8''{quote(full)}" if full != plain else "")
        return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": disposition,
                                 "Access-Control-Expose-Headers": "Content-Disposition"})

    @app.get("/api/v1/calendar")
    def calendar(db: DB, user: USER, date: str = "", calendar: str = "ad"):
        return calendar_info(date or str(today()), calendar)

    @app.get("/api/v1/calendar/range")
    def calendar_days(user: USER, start: str, end: str):
        return calendar_range(start, end)

    @app.post("/api/v1/periods/lock")
    def lock_period(data: s.LockIn, db: DB, user: USER):
        require(user, FINANCE)
        tenant = a.tenant_lock(db, user.tenant_id)
        if data.through > today() or (tenant.locked_through and data.through < tenant.locked_through):
            raise HTTPException(422, "Period locks can only advance through today")
        tenant.locked_through = data.through
        a.audit(db, user, "period.locked", tenant.id, {"through": str(data.through)})
        return {"locked_through": str(data.through)}

    @app.get("/api/v1/imports/templates/{kind}")
    def import_template(kind: str, db: DB, user: USER):
        require(user, FINANCE)
        if kind not in imports.TEMPLATES:
            raise HTTPException(404, "Unknown template")
        return Response(imports.TEMPLATES[kind], media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{kind}-template.csv"'})

    @app.post("/api/v1/imports/preview")
    def import_preview(data: s.ImportIn, db: DB, user: USER):
        require(user, FINANCE)
        batch = imports.preview(db, user, data)
        names = a.warehouse_names(db, [batch.rows[0].get("warehouse_id")]) if batch.kind == "opening_balances" and batch.rows else {}
        warehouse_id = next(iter(names), None)
        return {"id": batch.id, "valid": not batch.errors, "rows": batch.rows[:100], "row_count": len(batch.rows), "errors": batch.errors,
                "warehouse_id": warehouse_id, "warehouse": names.get(warehouse_id)}

    @app.post("/api/v1/imports/{batch_id}/commit")
    def import_commit(batch_id: str, db: DB, user: USER, idempotency_key: str = Header(default="")):
        require(user, FINANCE)
        batch = imports.commit(db, user, batch_id, idempotency_key)
        return {"id": batch.id, "committed": batch.committed, "rows": len(batch.rows)}

    @app.get("/api/v1/bank-statements")
    def bank_rows(db: DB, user: FIN, warehouse: WAREHOUSE):
        query = select(m.BankRow).where(m.BankRow.tenant_id == user.tenant_id)
        if warehouse:
            # A statement row belongs to a warehouse through the transaction it is matched to; unmatched rows belong to none.
            query = query.join(m.Document, m.BankRow.document_id == m.Document.id).where(m.Document.tenant_id == user.tenant_id, sc.document_filter(warehouse))
        return [{"id": x.id, "account": x.account, "date": str(x.date), "description": x.description, "amount": str(x.amount), "document_id": x.document_id} for x in db.scalars(query.order_by(m.BankRow.date.desc()))]

    @app.post("/api/v1/bank-statements", status_code=201)
    def bank_import(data: s.BankImport, db: DB, user: USER):
        require(user, FINANCE)
        a.tenant_lock(db, user.tenant_id)
        result = []
        for index, row in enumerate(imports.parse_csv(data.csv)):
            try:
                day, amount, description = date.fromisoformat(row["date"]), a.money(row["amount"]), row["description"][:300]
                if not amount.is_finite() or amount == 0 or abs(amount) > 99999999999:
                    raise ValueError("Invalid amount")
            except (KeyError, ValueError, ArithmeticError):
                raise HTTPException(422, f"Invalid bank statement row {index + 2}; use date,description,amount headers")
            fingerprint = hashlib.sha256(json.dumps([str(day), str(amount), description, data.account, row.get("reference", "")]).encode()).hexdigest()
            record = m.BankRow(tenant_id=user.tenant_id, account=data.account, date=day, description=description, amount=amount, fingerprint=fingerprint)
            db.add(record)
            db.flush()
            result.append({"id": record.id, "date": str(day), "description": description, "amount": str(amount)})
        a.audit(db, user, "bank.imported", user.tenant_id, {"rows": len(result)})
        return result

    @app.post("/api/v1/bank-statements/{row_id}/match")
    def bank_match(row_id: str, data: s.MatchIn, db: DB, user: USER):
        require(user, FINANCE)
        a.tenant_lock(db, user.tenant_id)
        row = a.owned(db, m.BankRow, row_id, user.tenant_id)
        doc = a.owned(db, m.Document, data.document_id, user.tenant_id)
        if row.document_id:
            raise HTTPException(409, "This statement transaction is already matched")
        if doc.status != "posted" or doc.date != row.date:
            raise HTTPException(422, "Match a posted transaction on the same date")
        journal = db.scalar(select(m.Journal).where(m.Journal.tenant_id == user.tenant_id, m.Journal.document_id == doc.id))
        amount = sum((x.debit - x.credit for x in db.scalars(select(m.LedgerLine).where(m.LedgerLine.tenant_id == user.tenant_id, m.LedgerLine.journal_id == (journal.id if journal else ""), m.LedgerLine.account == row.account))), a.ZERO)
        if amount != row.amount:
            raise HTTPException(422, "The account and exact signed amount must match")
        row.document_id = doc.id
        a.audit(db, user, "bank.matched", row.id, {"document_id": doc.id})
        return {"matched": True}

    @app.get("/api/v1/insights")
    def insight_snapshot(db: DB, user: FIN, warehouse: WAREHOUSE):
        return insights.snapshot(db, user.tenant_id, warehouse)

    @app.post("/api/v1/insights/ask")
    def ask(data: s.AskIn, db: DB, user: FIN, warehouse: WAREHOUSE):
        a.tenant_lock(db, user.tenant_id)
        usage = db.scalar(select(m.AIUsage).where(m.AIUsage.tenant_id == user.tenant_id, m.AIUsage.date == today()))
        if usage is None:
            usage = m.AIUsage(tenant_id=user.tenant_id, date=today(), requests=0)
            db.add(usage)
        if usage.requests >= settings.ai_daily_limit:
            raise HTTPException(429, "Your daily explanation limit is reached. Numeric insights remain available.")
        usage.requests += 1
        evidence = insights.snapshot(db, user.tenant_id, warehouse)
        result = insights.answer(data.question, data.language, evidence)
        db.commit()
        explanation = insights.provider_explanation(settings, data.question, data.language, evidence)
        if explanation:
            result["suggestion"], result["provider_status"] = explanation, "ai_assisted"
        elif settings.ai_api_key:
            result["provider_status"] = "fallback"
        return result

    @app.get("/api/v1/audit")
    def audit_log(db: DB, user: USER):
        # Owner only: transaction rows carry document numbers and totals from every warehouse.
        require(user, {"Owner"})
        rows = db.scalars(select(m.Audit).where(m.Audit.tenant_id == user.tenant_id).order_by(m.Audit.created_at.desc()).limit(500)).all()
        names = dict(db.execute(select(m.User.id, m.User.name).where(m.User.tenant_id == user.tenant_id)).all())
        # SQLite drops the zone on read; stored values are always UTC.
        stamp = lambda x: (x if x.tzinfo else x.replace(tzinfo=timezone.utc)).isoformat()
        return [{"id": x.id, "action": x.action, "record_id": x.record_id, "details": x.details, "user_id": x.user_id, "user_name": names.get(x.user_id), "created_at": stamp(x.created_at)} for x in rows]

    @app.post("/api/v1/jobs", status_code=201)
    def create_job(data: dict, db: DB, user: FIN, warehouse: WAREHOUSE):
        kind = data.get("kind")
        if kind not in {"insights", "pdf", "import"}:
            raise HTTPException(422, "Choose insights, pdf, or import")
        if kind == "pdf":
            sc.readable(db, user, data.get("document_id"))
        if kind == "import":
            require(user, FINANCE)
            a.owned(db, m.ImportBatch, data.get("batch_id"), user.tenant_id)
        payload = {k: data[k] for k in ["document_id", "batch_id"] if k in data}
        if kind == "insights" and warehouse:
            payload["warehouse_id"] = warehouse  # the worker also re-applies a staff member's own warehouse
        job = m.Job(tenant_id=user.tenant_id, created_by=user.id, kind=kind, payload=payload)
        db.add(job)
        db.flush()
        return {"id": job.id, "status": job.status}

    @app.get("/api/v1/jobs/{job_id}")
    def job_status(job_id: str, db: DB, user: FIN):
        job = a.owned(db, m.Job, job_id, user.tenant_id)
        if sc.assigned(user) and job.created_by != user.id:
            raise HTTPException(404, "Record was not found in your company")
        if job.kind == "pdf" and job.payload.get("document_id"):
            # Its result is the whole PDF: only for someone who may still see the document.
            sc.readable(db, user, job.payload["document_id"])
        own = sc.assigned(user)
        if job.kind == "insights" and own and job.result and job.result.get("warehouse_id") != own:
            # Worked out for another warehouse (or the whole company) before they were moved here.
            raise HTTPException(404, "Record was not found in your company")
        return {"id": job.id, "kind": job.kind, "status": job.status, "result": job.result, "attempts": job.attempts}

    dist = Path(__file__).parent.parent / "dist"
    if dist.exists():
        from starlette.exceptions import HTTPException as StarletteHTTPException
        class SPAFiles(StaticFiles):
            async def get_response(self, path, scope):
                # Starlette passes an OS path here (backslashes on Windows), so normalise before matching.
                if path.replace("\\", "/").startswith(("api/", "openapi")):
                    raise StarletteHTTPException(404)
                try:
                    return await super().get_response(path, scope)
                except StarletteHTTPException as error:
                    if error.status_code == 404 and "." not in path.rsplit("/", 1)[-1]:
                        return await super().get_response("index.html", scope)
                    raise
        app.mount("/", SPAFiles(directory=str(dist), html=True), name="web")
    return app


app = create_app()

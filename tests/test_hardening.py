"""Release 1.1 hardening: query time limits and the security headers on the app's pages."""
import base64
import hashlib
import json
import os
import re
from pathlib import Path
import pytest
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
postgres_only = pytest.mark.skipif(not os.getenv("HISAAB_TEST_DATABASE_URL"), reason="PostgreSQL-only time limit tests")


@postgres_only
def test_every_transaction_has_a_time_limit_and_reads_keep_their_snapshot(client):
    with client.app.state.session_factory() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        assert db.execute(text("SHOW statement_timeout")).scalar() == "25s"
        assert db.execute(text("SHOW transaction_isolation")).scalar() == "repeatable read"
    with client.app.state.session_factory() as db:
        assert db.execute(text("SHOW statement_timeout")).scalar() == "25s"


@postgres_only
def test_a_query_that_runs_too_long_is_stopped_with_a_clear_message(tmp_path):
    from fastapi.testclient import TestClient
    from api.main import create_app
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from uuid import uuid4
    base = os.environ["HISAAB_TEST_DATABASE_URL"]
    name = "hisaab_test_" + uuid4().hex
    admin = create_engine(make_url(base).set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        app = create_app(make_url(base).set(database=name).render_as_string(hide_password=False), testing=True, statement_timeout_seconds=1)

        def slow():
            with app.state.session_factory() as db:
                db.execute(text("SELECT pg_sleep(3)"))
        app.add_api_route("/api/v1/test-slow", slow)
        app.router.routes.insert(0, app.router.routes.pop())
        with TestClient(app, raise_server_exceptions=False) as c:
            response = c.get("/api/v1/test-slow")
        assert response.status_code == 503
        assert "took too long" in response.json()["detail"]
        assert "Nothing was saved" in response.json()["detail"]
        app.state.engine.dispose()
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def page_headers_in_vercel():
    config = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    routes = [r for r in config["routes"] if "headers" in r]
    assert len(routes) == 1, "one route sets the page headers"
    route = routes[0]
    assert route.get("continue") is True
    assert config["routes"].index(route) == 0, "the header route must come before the API and filesystem routes"
    assert not re.fullmatch(route["src"], "/api/v1/health"), "API responses keep the headers FastAPI sets"
    assert re.fullmatch(route["src"], "/") and re.fullmatch(route["src"], "/sales") and re.fullmatch(route["src"], "/assets/index.js")
    return route["headers"]


def test_vercel_sends_the_same_page_headers_as_the_api_server():
    from api.main import PAGE_HEADERS
    assert page_headers_in_vercel() == PAGE_HEADERS


def test_the_pages_cannot_be_framed_and_scripts_only_come_from_the_app():
    from api.main import PAGE_HEADERS
    policy = dict(part.strip().split(" ", 1) for part in PAGE_HEADERS["Content-Security-Policy"].split(";"))
    assert policy["frame-ancestors"] == "'none'"
    assert policy["object-src"] == "'none'"
    assert "unsafe-inline" not in policy["script-src"] and "unsafe-eval" not in policy["script-src"]
    assert PAGE_HEADERS["X-Frame-Options"] == "DENY"
    assert PAGE_HEADERS["X-Content-Type-Options"] == "nosniff"


def test_the_theme_script_in_index_html_is_allowed_by_its_hash():
    from api.main import PAGE_HEADERS
    scripts = re.findall(r"<script>(.*?)</script>", (ROOT / "index.html").read_text(encoding="utf-8"), re.S)
    assert len(scripts) == 1
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    assert f"'sha256-{digest}'" in PAGE_HEADERS["Content-Security-Policy"], "index.html's inline script changed: update its hash in PAGE_HEADERS and vercel.json"

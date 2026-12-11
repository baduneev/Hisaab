from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_DATABASE_URL = "postgresql+psycopg://hisaab:hisaab-local-only@127.0.0.1:55438/hisaab"


def normalize_database_url(url: str) -> str:
    """Turn a provider URL (postgres://..., Supabase/Vercel) into a SQLAlchemy psycopg URL.

    Drops provider-only query parameters such as ``supa=`` that libpq rejects, and keeps sslmode.
    """
    if not url.startswith(("postgres://", "postgresql://", "postgresql+")):
        return url
    parts = urlsplit(url)
    if parts.scheme in ("postgres", "postgresql"):
        parts = parts._replace(scheme="postgresql+psycopg")
    if parts.scheme.startswith("postgresql"):
        query = [(k, v) for k, v in parse_qsl(parts.query) if k in {"sslmode", "connect_timeout", "options", "application_name"}]
        if parts.hostname not in ("127.0.0.1", "localhost") and not any(k == "sslmode" for k, _ in query):
            query.append(("sslmode", "require"))
        parts = parts._replace(query=urlencode(query))
    return urlunsplit(parts)




class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = ""
    # Set by the Vercel Supabase integration; used when DATABASE_URL is not set.
    postgres_url: str = ""
    demo_mode: bool = False
    registration_enabled: bool = False
    cookie_secure: bool = True
    tax_billing_enabled: bool = False
    encryption_key: str = ""
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_daily_limit: int = 25
    session_hours: int = 12
    statement_timeout_seconds: int = 25  # 0 turns the database time limit off
    # Public address people open in their browser; reset links point here.
    app_url: str = "http://127.0.0.1:5188"
    # "console" prints emails to the API log (development); "resend" or "smtp" sends them.
    mail_backend: str = "console"
    resend_api_key: str = ""
    mail_from: str = "Hisaab <no-reply@localhost>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    password_reset_minutes: int = 30
    # Bot protection. AUTH_CHALLENGE turns on the proof-of-work check for sign-in, sign-up and
    # reset requests; AUTH_CHALLENGE_SECRET signs the puzzles (any long random string, the same
    # on every instance). SHARED_RATE_LIMITS keeps failure counters in the database; it is
    # turned on automatically on Vercel, where many instances serve one site.
    auth_challenge: bool = False
    auth_challenge_secret: str = ""
    shared_rate_limits: bool = False



    @field_validator("*", mode="before")
    @classmethod
    def _strip_text(cls, value):
        # Values pasted via some shells arrive with a BOM or trailing newline.
        return value.strip().lstrip("﻿").strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _resolve_database_url(self):
        self.database_url = normalize_database_url(self.database_url or self.postgres_url or LOCAL_DATABASE_URL)
        return self


settings = Settings()

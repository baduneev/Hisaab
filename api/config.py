from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://hisaab:hisaab-local-only@127.0.0.1:55438/hisaab"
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


settings = Settings()

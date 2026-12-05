"""Create a new private pilot .env; generate values locally and never print secrets."""
import os
from pathlib import Path
import secrets
from cryptography.fernet import Fernet

def main():
    password = secrets.token_hex(32)
    key = Fernet.generate_key().decode("ascii")
    env = (
        f"POSTGRES_PASSWORD={password}\n"
        f"DATABASE_URL=postgresql+psycopg://hisaab:{password}@127.0.0.1:55438/hisaab\n"
        f"ENCRYPTION_KEY={key}\nDEMO_MODE=false\nREGISTRATION_ENABLED=false\n"
        "COOKIE_SECURE=true\nTAX_BILLING_ENABLED=false\n"
    )
    target = Path(".env")
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        stream.write(env)
    print("Created .env. Store its secrets in the agreed password manager before launch.")

if __name__ == "__main__":
    main()

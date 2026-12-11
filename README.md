# Hisaab

An accounting application for Nepal’s trading and wholesale businesses, built with React + TypeScript + Vite, FastAPI, and PostgreSQL.

**This is an operational MVP for evaluation and a supervised pilot. It is not IRD-approved billing software. Live VAT/tax invoices and CBMS submission are disabled.** Enabling `TAX_BILLING_ENABLED` deliberately fails startup until a verified implementation is released.

## Quick start with Docker

Requires Git and Docker Desktop (or Docker Engine with the Compose v2 plugin). Start Docker before running these commands. Python and Node are needed only for native development and the host-side verification/backup scripts.

```sh
git clone https://github.com/baduneev/Hisaab.git
cd Hisaab
```

Copy the example environment file:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```sh
# macOS / Linux
cp .env.example .env
```

Build and start the application:

```sh
docker compose up -d --build --wait
```

Open **http://127.0.0.1:8008**. API documentation is at **http://127.0.0.1:8008/docs**. Database migrations and sample-data setup run automatically. The worker processes queued PDFs, imports, and insight jobs. All three containers restart automatically after a crash or a reboot of Docker/the host (`restart: unless-stopped`), and their logs rotate at 5 × 10 MB per service.

The sample owner login is **`owner@hisaab.demo` / `Hisaab-demo-2026!`**. `.env.example` enables this demo and HTTP cookies for local use. Self-service registration is off by default; set `REGISTRATION_ENABLED=true` to let visitors create an empty, isolated company from the sign-in page. Every dashboard figure is derived from posted transactions. For real deployments, use a clean database and `DEMO_MODE=false`; changing the flag does not delete an existing demo account.

Database files persist in the `hisaab_data` Docker volume. Stop all services while keeping the data with `docker compose stop`; a stopped service stays stopped until you start it again. Inspect startup problems with `docker compose logs --tail=100 api worker database`; ports **8008** and **55438** must be available on the host.

## Native development on Windows

Requires Python 3.11+, Node 22+, and Docker Desktop. Clone the repository as above, then run from its root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start.ps1
```

The script installs locked dependencies, builds the interface, starts the dedicated PostgreSQL container on **55438**, migrates the database, and serves the application at **http://127.0.0.1:8008**. It uses one API worker. Existing installations can use `scripts/start.ps1 -NoInstall` after building updated source.

For frontend development, after the initial setup, start the API in one terminal:

```powershell
.venv/Scripts/python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8008 --reload --reload-dir api
```

Start Vite in a second terminal:

```powershell
npm run dev
```

Open **http://127.0.0.1:5188**. API documentation: **http://127.0.0.1:8008/docs**.

If the Docker API is already running, stop it before starting a development API on the same port: `docker compose stop api worker`. To stop the complete local deployment while keeping its database volume, run `docker compose stop`.

For native development on macOS/Linux, use `python3 -m venv .venv`, activate it with `source .venv/bin/activate`, then run `pip install -r requirements.lock.txt`, `npm ci`, `npm run build`, `docker compose up -d --wait database`, and `python -m alembic upgrade head`. Start `python -m uvicorn api.main:app --host 127.0.0.1 --port 8008 --reload --reload-dir api` and `npm run dev` in separate terminals. Copy `.env.example` to `.env` first. Run `python -m api.worker` in a third terminal when testing queued jobs.

## Configuration

Keep local settings and secrets in `.env`, which Git ignores. Use server-side secrets in a hosted deployment.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Native API database connection; defaults to the local database on port 55438. Compose supplies its own internal database address. |
| `POSTGRES_PASSWORD` | Compose database password; the example value is for local development. If changed, also update the password in `DATABASE_URL` for native tools. Changing it does not reset a password in an existing database volume. |
| `DEMO_MODE` | `true` creates the labeled sample company and shows its login on the sign-in page; use `false` with a clean database for real businesses. |
| `REGISTRATION_ENABLED` | `false` (default) hides sign-up and rejects `/auth/register`; create companies with `python -m api.admin create-company`. `true` allows self-service sign-up. |
| `COOKIE_SECURE` | `false` for local HTTP; `true` behind HTTPS. |
| `ENCRYPTION_KEY` | Fernet key required by backup creation and restoration; see the backup instructions below. |
| `STATEMENT_TIMEOUT_SECONDS` | Longest a single database query may run, default `25`, under Vercel's 30-second request limit. A query that runs longer is stopped, nothing is saved, and the user is told to try again. `0` turns the limit off. |
| `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL` | Optional HTTPS OpenAI-compatible provider URL, server-side credential, and model identifier. Leave blank to use deterministic insights. |
| `AI_DAILY_LIMIT` | Maximum AI requests per tenant per day; defaults to 25. |
| `APP_URL` | The address people open in their browser, for example `https://books.example.com`. Password reset links point here. |
| `MAIL_BACKEND` | `console` (default) writes reset emails to the API log instead of sending them; use it only for development. `resend` sends them through Resend. `smtp` sends through any other provider's SMTP relay (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, STARTTLS on 587). The API refuses to start if the chosen backend is missing its settings. |
| `RESEND_API_KEY` | Resend API key, created with **Sending access** only (it starts with `re_`). Keep it in `.env` or your host's secret store, never in frontend code. |
| `MAIL_FROM` | Sender, for example `Hisaab <no-reply@mail.example.com>`. The domain must be verified in Resend: add the DNS records Resend shows (SPF and DKIM), plus a DMARC record, so reset emails reach inboxes rather than spam. |
| `PASSWORD_RESET_MINUTES` | How long a reset link works; defaults to 30. |
| `FORWARDED_ALLOW_IPS` | Addresses allowed to set `X-Forwarded-For` and `X-Forwarded-Proto`. Compose trusts private ranges, which is safe because the API port is published on loopback only: requests arrive from the host's reverse proxy through Docker's gateway. The API then sees each visitor's real address (sign-in limits) and `https` (same-origin check, HSTS). If you publish the port more widely, set this to the proxy's exact address. |
| `TAX_BILLING_ENABLED` | Must remain `false`; live tax billing is not implemented. Compose enforces `false`. |

After changing Docker environment settings, rerun `docker compose up -d` so the containers are recreated with the new configuration. Never put AI keys in `VITE_*` variables or frontend code.

## Creating the first company

With registration disabled, create each client company and its Owner on the server. The command prompts for the password without echoing it (or reads `HISAAB_OWNER_PASSWORD`):

```sh
# Docker deployment
docker compose exec api python -m api.admin create-company --company "Client Traders" --name "Owner Name" --email owner@example.com

# Native installation
.venv/Scripts/python.exe -m api.admin create-company --company "Client Traders" --name "Owner Name" --email owner@example.com
```

The Owner then signs in and adds staff accounts from Settings.

## Repository layout

| Path | Contents |
| --- | --- |
| `web/` | React interface and generated API types |
| `api/` | FastAPI routes, accounting engine, reports, jobs, and insights |
| `migrations/` | Alembic database migrations |
| `tests/`, `e2e/` | Accounting/API acceptance tests and Playwright browser tests |
| `scripts/` | Setup, API type generation, reconciliation, and encrypted backups |
| `docs/` | Verification evidence and launch-readiness requirements |

## Implemented workflows

- Company registration, hashed passwords, expiring HttpOnly sessions, five server-enforced roles, multiple branches/warehouses, fiscal-period locks, and append-only audit history.
- Team management for Owners: change roles, deactivate and reactivate accounts, and set temporary passwords. Deactivation and password resets end that person's sessions on every device; any user can change their own password under Settings → My account, which signs out their other devices. A company always keeps an active Owner, and Owners cannot change their own access.
- Password reset by email: "Forgot password?" on the sign-in page emails a one-time link that works for 30 minutes. The answer is the same whether or not the address has an account, only a hash of the link's token is stored, a newer link replaces an older one, and requests are rate-limited per address and per email. Saving the new password ends every session and emails a confirmation. Staff who can't reach their inbox can still ask an Owner to set a temporary password.
- Customer/supplier records, PAN validation, credit terms, invoice history, running statements, aging, partial payments, invoice allocations, and unallocated advances.
- Quotations, sales, cash sales, discounts, purchase orders, goods receipts, supplier bills, original-document-linked returns, expenses, balanced journals, and exact manual journal reversals.
- Perpetual inventory, decimal quantities, pack conversion, moving weighted-average cost, original sale-cost restoration on returns, stock transfers, adjustments, and opening stock.
- Profit/loss, balance sheet, trial balance, cash movement summary, aging, historical inventory valuation, product margins, printable reports, CSV exports, and bilingual PDF transaction records.
- English/Nepali navigation and primary workflows; BS/AD transaction-date input and display, NPR grouping, Nepal time and BS fiscal-year numbering. Some accountant-facing account names and technical CSV headers remain English. Supported calendar range comes from the pinned `nepali-datetime` library.
- CSV templates, full-file validation, preview and atomic commit for products, contacts, opening stock, and balanced opening journals. Opening journals must exclude inventory; opening-stock entries create the inventory control balance.
- Manual CSV bank reconciliation against the same account, exact signed amount, and transaction date. Optional bank-provided reference distinguishes otherwise identical statement rows.
- Evidence-linked insights for collections, reorder thresholds, no recorded sales for 60 days, product margin changes, customer concentration, and comparable-period gross profit.
- Optional AI explanations through an HTTPS OpenAI-compatible provider. The model receives aggregate figures and a classified topic, never raw user questions, customer identities, credentials, arbitrary SQL, or write tools. Provider failure keeps deterministic explanations and evidence available; daily request caps apply.
- Durable jobs for imports, PDF generation, and insight snapshots. Run `.venv/Scripts/python.exe -m api.worker` in a separate process, or use the `worker` service that `docker compose up -d` starts. Workers recheck tenant and user access before execution. A crashed worker transaction rolls back so a pending job can be picked up again; completed/failed jobs remain inspectable through the API.

## Accounting guarantees and intentional limits

Posting requires an `Idempotency-Key`. PostgreSQL serializes each company’s posting operations, so numbering, allocations, and stock changes are atomic. Concurrent duplicate requests return the same posted result. Posted documents, journals, ledger lines, stock movements, allocations, and audit entries cannot be edited or deleted by application operations. PostgreSQL triggers also reject mutation of these records and enforce balanced journals and inventory/control-account reconciliation at commit.

The stock ledger rejects negative quantities, negative values, future postings, and stock dates before the company’s latest posted stock date. Returns cannot exceed the original quantity. Supplier billing consumes a full goods receipt once and creates no additional stock movement. In v1, supplier billing after an unbilled purchase return is blocked for accountant review. Purchase-return cost differences are booked explicitly as stock adjustment expense.

Draft updates use `If-Match` versions; posting is always online. On-device drafts are keyed by company and user and are removed after successful server saving. The most recent 200 transactions load in the main transaction list; the API supports `limit` and `offset`. Reports use posted records, with current operational stock alerts labeled separately from historical financial figures. The cash flow report is a cash movement summary, not a statutory cash flow classification. Accounting corrections beyond linked returns and manual-journal reversals need an accountant-guided workflow.

Deferred: payroll, fixed-asset schedules, manufacturing, batch/expiry or serial tracking, foreign currency, intercompany consolidation, OCR, demand forecasting, payment-provider integrations, tax return filing, and production IRD/CBMS connectivity.

## Verification

```powershell
# Fast SQLite acceptance suite (PostgreSQL-specific cases skip explicitly)
.venv/Scripts/python.exe -m pytest -q

# Full PostgreSQL suite: creates and removes disposable hisaab_test_* databases
$env:HISAAB_TEST_DATABASE_URL = $env:DATABASE_URL
# If DATABASE_URL is in .env rather than shell environment, use the local URL:
$env:HISAAB_TEST_DATABASE_URL = 'postgresql+psycopg://hisaab:hisaab-local-only@127.0.0.1:55438/hisaab'
.venv/Scripts/python.exe -m pytest -q

npm run build
npx playwright install chromium
npm test
.venv/Scripts/python.exe scripts/check_books.py
```

The PostgreSQL test account needs database-creation privileges because each test receives an isolated disposable database. CI runs against PostgreSQL and checks generated API types. API contract regeneration: `npm run api:types` with the API running. `web/generated/api.ts` and `openapi.json` are generated artifacts.

Browser tests cover contact creation, invoice draft recovery and posting, English/Nepali mobile navigation, report and insight evidence links, offline behavior, and desktop/mobile screenshots. PDF QA: `python scripts/render_sample_pdf.py`, then render `artifacts/pdf/bilingual-invoice.pdf` with Poppler. The Noto fonts are distributed under the included OFL license.

To run the same browser suite against the built Docker application, set `$env:HISAAB_WEB_URL='http://127.0.0.1:8008'` before `npm test`. Latest observed results are recorded in [verification](docs/verification.md).

## Backups and deployment

Generate a backup encryption key and store it in a secret manager or the ignored local `.env`:

```powershell
.venv/Scripts/python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
.venv/Scripts/python.exe scripts/backup.py create
.venv/Scripts/python.exe scripts/backup.py verify-restore backups/<backup>.enc --database hisaab_restore_<unique_suffix>
```

Backups use a consistent exported PostgreSQL snapshot and Fernet authenticated encryption. Restore drills require a new `hisaab_restore_*` database and compare checksums, record counts, journal balances, and inventory reconciliation. They never overwrite the application database. Keep the encryption key separately from the backup. The backup helper targets the local Compose database by default. With `BACKUP_PG_TOOLS=local` it runs `pg_dump` and `pg_restore` from `PATH` against `DATABASE_URL` and dumps only the `public` schema, which is how `.github/workflows/backup.yml` backs up the hosted database every night and restores each backup into a throwaway server to check it. That workflow's header lists the two repository secrets it needs. Backups currently encrypt in memory, so very large databases need a streaming backup service.

`scripts/backup-daily.ps1` is suitable for a daily Windows Task Scheduler job. No operating-system task or future schedule is installed automatically. Configure off-device encrypted storage, retention, alerts, and regular restore drills before real data is stored.

`docker compose up --build api` builds the complete application. The API and database bind to loopback. `Caddyfile.example` provides the HTTPS reverse-proxy configuration: replace the example domain and set `COOKIE_SECURE=true`, `DEMO_MODE=false`, a strong database password, and a separate encryption key. Caddy replaces any `X-Forwarded-For` a visitor sends with the visitor's real address, and the API trusts it only from the private Docker gateway (`FORWARDED_ALLOW_IPS`). Use a non-superuser database runtime role and a separate migration role; the included local Compose account is for development. Sign-in limits count failures only: 30 per visitor address and 10 per account in 15 minutes, and a successful sign-in clears that account's count. One API worker is intentional because these limits are process-local; a scaled deployment needs a shared gateway limiter. Pin infrastructure images to reviewed digests when deploying.

Operational probes: `/api/v1/health` for readiness, `scripts/check_books.py` for per-company reconciliation, structured API failure logs, and `/api/v1/jobs/{id}` for job failures. Credentials and request bodies are excluded from application failure logs. Store AI credentials only in server-side environment secrets. No public deployment or production account changes are made by local setup.

## Before production tax billing

See [launch readiness](docs/launch-readiness.md) for the remaining IRD, accountant, customer-validation, and pilot requirements. Completion of automated tests does not establish statutory compliance or substitute for a reconciled monthly pilot close.

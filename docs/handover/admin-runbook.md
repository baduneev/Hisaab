# Hisaab pilot operations
Release baseline reviewed: e2a85ec (upstream PR #1). Status: prepared for supervised deployment. Record actual results and timestamps below. The client-facing documents accompany this runbook.

## Host and HTTPS (T5)
Record the approved host, payer, domain, DNS owner, SSH operator and rollback contact. Use Linux, Docker Engine with Compose, Caddy on the host, Python at the version in pyproject.toml, cron, flock, systemd journal and rclone. Restrict inbound traffic to HTTP/HTTPS and administrator SSH. Verify SSH access in a second session before tightening firewall rules. Bind the API and Postgres to loopback as in compose.yaml. Point DNS A (and AAAA only if routed) at this host. Replace accounting.example.com in Caddyfile.example with the real name. On a shared host, merge the site block into the existing Caddyfile. Validate with caddy validate --config /etc/caddy/Caddyfile before systemctl reload caddy.
Proxy handoff for Neev: host Caddy forwards to 127.0.0.1:8008 through Docker. Observe the actual immediate peer on this host and trust only that peer for forwarded headers. Confirm independent client IPs before launch.
Verify externally that HTTP redirects to the correct HTTPS origin, the certificate matches the domain, and GET /api/v1/health returns status ok, database ready and tax_billing_enabled false. Test that ports 8008 and 55438 are unreachable externally.

## Clean installation, startup and recovery (T6)
Check out the agreed merged release in /opt/hisaab. In the checkout create .venv and install requirements.lock.txt and the project. Run .venv/bin/python ops/init_pilot_env.py once on the host. It exclusively creates a 0600 .env with generated database and Fernet secrets. Transfer both to the approved shared password manager, separately from off-site storage. Keep the encryption key for every retained backup made with it. Do not print or attach the .env.
Use a fresh Compose project and unused database volume. Inspect docker compose ls, docker volume ls and docker compose ps first. If a volume already holds records, stop and identify it. Never use down -v to clean production. From the repository root run `docker compose up -d --build --wait` and docker compose ps. Check logs with docker compose logs --tail=100 api worker database; keep customer data out of support messages. Restart a single service with docker compose restart api (or worker). For schema changes take a verified backup first. Restore to a separate database before any cutover; preserve the original.
The database, API and worker start by default with `restart: unless-stopped`. Verify all three after a host reboot. Before first login, check `GET /api/v1/auth/options` returns both `registration_enabled: false` and `demo_mode: false`.
After migrations, create the first Owner from the project directory on the trusted host:
```sh
docker compose exec api python -m api.admin create-company --first-only \
  --company "Client company" --name "Owner name" --email owner@example.com
```
Substitute the approved client details. Enter the password at the hidden prompt. The first-only option refuses an existing tenant. This command runs in the API container. The host Python environment is used for operations scripts such as backups.


## Backups and restore drill (T7)
Provision a dedicated off-site object prefix in a separate account or failure domain. Set 30-day expiry; for versioned S3 buckets include noncurrent versions. Merge the rule in ops/s3-retention-rule.json with existing rules only after checking its exact prefix. Configure a root-only rclone remote with read/write and verification access to that prefix. Keep the Fernet key out of the backup store.
Install ops/backup.env.example at /etc/hisaab/backup.env mode 0600. Set HISAAB_ROOT, BACKUP_REMOTE and RCLONE_CONFIG. Run as the same identity as cron:
    set -a; source /etc/hisaab/backup.env; set +a
    bash "$HISAAB_ROOT/ops/offsite.sh" backup
    bash "$HISAAB_ROOT/ops/offsite.sh" drill <filename-from-first-command>
The wrapper uses the repository snapshot manifest, Fernet encryption, SHA-256 upload check and verify-restore. It creates a fresh hisaab_restore_* database. Confirm checksum_verified, manifest_matches and inventory_reconciled. Record the object name, UTC time, restore duration and reviewer. The restored copy holds sensitive data; retain or dispose of that exact drill database according to the agreed access and retention policy.
Install ops/hisaab-backup.cron as /etc/cron.d/hisaab-backup (root:root, 0644). It runs at 02:15 in the cron host time zone. Record that zone, verify the next unattended upload, and inspect journalctl -t hisaab-backup. Alert if no successful object arrives within the agreed daily window. A manual run alone does not prove the schedule.

## Uptime and incident response (T8)
Create an external HTTPS check targeting the exact /api/v1/health URL every 5 minutes; require HTTP 200 and status ok, check certificate expiry, and register both operators. Test alert and recovery delivery using the monitor's test facility. Record the monitor ID, recipients and two acknowledgements. During an outage, check external DNS/TLS, then systemctl status caddy, docker compose ps and service logs. If health fails or figures diverge, pause posting and continue in the existing books. Record incident times before restarting.

## Live acceptance and client handover (T9b, T10)
The existing e2e suite logs in as a demo user and writes transactions. Run it only against isolated demo/staging data. For production, use npm ci, npx playwright install chromium, and node ops/live-smoke.mjs with HISAAB_WEB_URL and OWNER_, ACCOUNTANT_, SALES_, WAREHOUSE_, VIEWER_ EMAIL/PASSWORD variables injected by the approved secret manager. Use designated accounts and record stdout and release SHA; never capture secrets. The live smoke signs in and reads, checks access and signs out.
Manually verify Owner can manage staff; Accountant can inspect reports and ledger; Sales can open a sales draft; Warehouse can inspect stock; Viewer can inspect reports without posting. Confirm the company name in each session. With the client present, agree test data, post one sale and receipt, inspect reports and reverse both through the supported workflow. Record document and reversal references privately. Do not fabricate or post test transactions into real books without client agreement.
Obtain the client's company identity, named Owner, email addresses and approved staff-role mapping. After T2, use Owner > Settings to create named accounts. Deliver each temporary password in person or in a verified phone call; record delivery time only. Each user changes it and verifies their own login. Test offboarding using a designated test account. If the team agrees an Owner-only handover, document the exception, operator-assisted recovery and actual drill results in the signed note.
Give the client both handover PDFs, this runbook, the operations contact, alert hours and the reconciliation date. Leave sign-off pending until the client acknowledges it.

## Go/no-go evidence
Record host/domain and deployed commit; HTTPS/health result; public signup denial; restart test; secret custodian and vault reference; backup prefix/lifecycle and unattended run; restored object and reconciliation; monitor ID and delivery confirmation; five role results; named account delivery confirmation; signed limitations and month-end date. Any unverified item stays open.

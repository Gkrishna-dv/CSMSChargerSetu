# ChargerSetu Production Deployment Guide

> **Safety Gate**: Do **NOT** enable live production payments (`PAYMENT_GATEWAY_MODE=production`), live WhatsApp credentials, or physical charger firmware deployment until:
> 1. Valid production gateway / Meta credentials are provisioned in a secrets manager.
> 2. HTTPS & WSS certificates are active and verified.
> 3. Target physical charger models have passed hardware validation and have verified `ChargerCapability` profiles.

## 1. Deployment Artifacts Included

- [`Dockerfile`](../Dockerfile): Multi-stage build (Node 22 frontend bundle + Python 3.12-slim runtime), non-root user `chargersetu`, automatic `alembic upgrade head` on startup, single Uvicorn worker (`--workers 1`), excludes `tests/` and simulators, built-in `/health/ready` `HEALTHCHECK`.
- [`docker-compose.prod.yml`](../docker-compose.prod.yml): PostgreSQL 16 (`postgres:16-alpine`), ChargerSetu backend+SPA, Caddy 2 automatic HTTPS/WSS reverse proxy, persistent named volumes (`pgdata`, `firmware_storage`).
- [`deploy/Caddyfile`](../deploy/Caddyfile): Automatic Let's Encrypt TLS + WebSocket proxy for `/ws/*`.
- [`deploy/nginx.conf`](../deploy/nginx.conf): Alternative Nginx TLS 1.2/1.3 + long-lived WebSocket (`proxy_read_timeout 3600s`) configuration.
- [`backend/.env.example`](../backend/.env.example): Full environment template with safe defaults (`PAYMENT_GATEWAY_MODE=sandbox`, `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`).
- [`scripts/backup_postgres.sh`](../scripts/backup_postgres.sh) & [`scripts/restore_postgres.sh`](../scripts/restore_postgres.sh): Compressed `pg_dump` backups with SHA-256 checksum verification and safe restore.

## 2. Step-by-Step Production Rollout

### Step 1: Prepare Environment File
```bash
cp backend/.env.example .env.prod
```
Edit `.env.prod` and set strong, unique values for:
- `POSTGRES_PASSWORD` and `DATABASE_URL=postgresql+asyncpg://chargersetu:<POSTGRES_PASSWORD>@postgres:5432/chargersetu`
- `SESSION_SECRET` (64+ hex characters)
- `ADMIN_SETUP_CODE` (one-time bootstrap secret; rotate/remove after initial admin creation)
- `CORS_ORIGINS=https://<your-domain>`
- `COOKIE_SECURE=true` and `COOKIE_SAMESITE=lax`
- `OCPP_REQUIRE_BASIC_AUTH=true`
- `OCPP_HEARTBEAT_TIMEOUT_SECONDS=180`
- `FIRMWARE_STORAGE_DIR=/var/lib/chargersetu/firmware`
- Keep `PAYMENT_GATEWAY_MODE=sandbox` and leave `WHATSAPP_ACCESS_TOKEN` empty until final smoke tests pass.

### Step 2: Configure Domain & TLS (HTTPS + WSS)
- Edit `deploy/Caddyfile` with your domain (`csms.yourdomain.com`), ensuring DNS `A`/`AAAA` records point to the server and ports `80`/`443` are open.
- Or use `deploy/nginx.conf` if terminating TLS via Nginx / Cloud Load Balancer. Ensure idle WebSocket timeout is at least `3600s` so long-lived OCPP 1.6J connections are not prematurely dropped.

### Step 3: Launch Stack & Run Migrations
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```
The container entrypoint automatically runs `alembic upgrade head` (`0001_step2_csms_ocpp` → `0002_step3_ev_firmware_power` → `0003_step4_ecosystem`) before launching Uvicorn with `--workers 1`.

### Step 4: Verify Readiness & Health
```bash
curl -fsS https://<your-domain>/health/ready
curl -fsS https://<your-domain>/metrics
```
Confirm `"database": "ok"`, `"watchdog_running": true`, and `"payment_gateway_mode": "sandbox"`.

### Step 5: Configure Automated PostgreSQL Backups
Schedule `scripts/backup_postgres.sh` via cron (e.g., daily at 02:00 UTC) and copy encrypted dumps off-host:
```bash
0 2 * * * /opt/chargersetu/scripts/backup_postgres.sh /var/backups/chargersetu >> /var/log/chargersetu-backup.log 2>&1
```
Test restore quarterly against a staging database using `scripts/restore_postgres.sh <backup.sql.gz>`.

## 3. Enabling External Integrations (Gated)

### Payment Gateway (Razorpay)
1. Complete sandbox QR payment, webhook, and refund tests first.
2. Set `PAYMENT_GATEWAY_MODE=production`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`.
3. Configure Razorpay dashboard webhook to `https://<your-domain>/api/v1/webhooks/razorpay`.

### Official WhatsApp Business API (Meta Cloud API)
1. Configure `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, and `WHATSAPP_VERIFY_TOKEN`.
2. Register webhook `https://<your-domain>/api/v1/webhooks/whatsapp` in Meta Developers console and verify the `GET` challenge succeeds.

### Firmware Binary Storage
1. Ensure `/var/lib/chargersetu/firmware` is backed by a persistent volume (`firmware_storage`) with backups and strict filesystem permissions (`700`).
2. Only upload signed/authorized manufacturer binaries, verify SHA-256, obtain admin approval, and validate on a test bench charger before fleet rollout.

## 4. Logging & Monitoring

- Application emits structured logs (`LOG_LEVEL=INFO`) including method, path, status code, and `X-Response-Time-Ms`.
- Poll `/health/ready` for load-balancer / uptime monitoring and scrape `/metrics` for connected chargers, active sessions, OCPP log buffer depth, and watchdog health.
- Single-worker architecture is mandatory while `OcppManager` stores active WebSocket sockets in-process.

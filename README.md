# ChargerSetu v3.1.0

EV charging network operations console for Mahed Corporation Pvt Ltd. The repository contains a React 19 + TypeScript + Vite frontend in `frontend/` and a Python FastAPI + SQLAlchemy async service in `backend/`. The backend uses PostgreSQL through the `asyncpg` driver.

## Run locally in VS Code

Prerequisites: Node.js 20+, pnpm 10.24.0, Python 3.11+, and PostgreSQL 14+ running locally.

Create a PostgreSQL database and user once. In `psql` (or pgAdmin), run:

```sql
CREATE USER chargersetu_user WITH PASSWORD 'change-this-password';
CREATE DATABASE chargersetu OWNER chargersetu_user;
```

From the repository root, copy the environment files and set `backend/.env`:

```powershell
Copy-Item frontend\.env.example frontend\.env
Copy-Item backend\.env.example backend\.env
```

```dotenv
DATABASE_URL=postgresql+asyncpg://chargersetu_user:change-this-password@127.0.0.1:5432/chargersetu
```

The username in the SQL example and URL must match. The backend creates the current SQLAlchemy schema automatically at startup and applies the small compatibility upgrades needed by older installations. It does not seed example stations, chargers, sessions, revenues, users, or demo simulator traffic.

Install and start the backend in one VS Code terminal:

```powershell
py -3 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --app-dir backend
```

Start the frontend in a second VS Code terminal:

```powershell
pnpm install
pnpm --dir frontend dev --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000`. The API and interactive docs are at `http://127.0.0.1:8000` and `http://127.0.0.1:8000/docs`. If PowerShell reports that a path does not exist, first run `Get-Location` and `cd` to the actual project folder. Quote paths that contain spaces.

On macOS/Linux, the equivalent commands are:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
backend/.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --app-dir backend
pnpm install && pnpm --dir frontend dev --host 127.0.0.1 --port 3000
```

## Configuration and deployment

`frontend/.env.example` documents `VITE_DATA_MODE`, `VITE_API_BASE_URL` and `VITE_WS_URL`. `backend/.env.example` documents `DATABASE_URL`, the local account setup mode, `OCPP_HEARTBEAT_INTERVAL`, `GST_PERCENT`, CORS origins, and optional WhatsApp/Razorpay integration hooks.

For a managed PostgreSQL provider, set `DATABASE_URL` as a runtime secret, for example:

```dotenv
DATABASE_URL=postgresql://user:password@host:5432/database?sslmode=require
```

The backend normalizes standard PostgreSQL URLs to `postgresql+asyncpg` and enables TLS for `sslmode=require`, `verify-ca`, or `verify-full`. Do not commit real passwords, API keys, or provider URLs to the repository. The Docker image installs `backend/requirements.txt`, so deployment uses the same PostgreSQL driver and runtime configuration automatically.

Back up PostgreSQL with the provider's automated backups or with `pg_dump`, and test restoring those backups before putting the CSMS into production. Do not rely on a container filesystem for database storage.

## Sign-in and employee accounts

All dashboard routes require a real username/password session. On a fresh database, the login screen offers a one-time first-account form. Create a normal username and password once, then sign in with those credentials. Admins can create employee accounts in Team & Roles with a username and a password of at least 12 characters. Passwords are Argon2-hashed, sessions are opaque database-backed HTTP-only cookies, state-changing API requests require a CSRF token, and failed sign-ins are rate-limited.

## QR-to-WhatsApp charging workflow

The public charger QR page now offers a customer flow that opens WhatsApp with a pre-filled message such as `I want to use charger chargersetu-01`, shows the two charging choices (pay by amount or pay by time), lets the customer choose UPI, Google Pay, PhonePe, Paytm UPI, BHIM, card, net banking, or wallet, collects the charger, customer mobile number, and requested value, then creates a payment order. The selected method is recorded with the order and is ready to map to a provider checkout. The local/demo gateway verifies the order before creating a `ChargingSession` and dispatching an OCPP `RemoteStartTransaction`. When the charger is not connected or does not accept the command, the payment remains recorded but the UI explicitly reports that physical charging was not confirmed. Configure `WHATSAPP_BUSINESS_NUMBER` for a direct WhatsApp business deep link; actual Meta webhook replies and live payment methods still require provider credentials, hosted/tokenised checkout integration, and webhook signature verification.

## OCPP 1.6J demo

Charger WebSocket endpoint: `ws://127.0.0.1:8000/ws/ocpp/{charger_id}`. Dashboard telemetry stream: `ws://127.0.0.1:8000/ws/dashboard`. The backend accepts BootNotification, Heartbeat, MeterValues, StatusNotification, StartTransaction and StopTransaction CALLs. OCPP operations are sent to a currently connected charger; if it is offline, the API returns `NotConnected` and explicitly reports that no physical command was sent. Demo simulation is disabled by default. The charger-device WebSocket currently identifies a charger by its ID and does not yet implement per-device credentials; restrict that endpoint to trusted networks until device authentication is added. Dashboard sessions do not authenticate charger devices. The dashboard WebSocket separately requires a short-lived, single-use ticket obtained through the authenticated CSRF-protected API.

See `plan.md` for design/architecture decisions and `TODO.md` for the detailed outcomes from the product specification.

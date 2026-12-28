# ChargerSetu Local Setup Guide

## Prerequisites

- **Python 3.12+** (with `venv`)
- **Node.js 20+ / 22+** and **pnpm 9+**
- **PostgreSQL 16** (optional locally — SQLite via `aiosqlite` works out of the box for local development)
- **Expo CLI / Node.js** (only if running the optional `mobile/` React Native app)

---

## 1. Backend Setup (FastAPI + Alembic)

### Windows (PowerShell)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Copy environment template and edit secrets (ADMIN_SETUP_CODE, SESSION_SECRET)
Copy-Item .env.example .env

# Run database migrations
.\.venv\Scripts\alembic.exe upgrade head

# Start backend server (single worker required for OCPP WebSocket registry)
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Linux / macOS (bash)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

> **Local HTTP Cookie Note**: In `.env`, set `COOKIE_SECURE=false` when serving the local dev server over plain `http://localhost` so browsers store the session cookie. **Never** set `COOKIE_SECURE=false` in production HTTPS deployments.

---

## 2. Frontend Setup (React 19 + Vite)

```powershell
# From repository root
pnpm install

# Development server (proxies /api and /ws to http://127.0.0.1:8000)
pnpm --dir frontend run dev

# Production typecheck + bundle build
pnpm --dir frontend run build
```

Open `http://localhost:5173` in your browser. On first launch, complete the one-time admin account setup using the `ADMIN_SETUP_CODE` from `backend/.env`.

---

## 3. Running Automated Tests

```powershell
# Backend full validation suite (Steps 2-5)
& ".\backend\.venv\Scripts\pytest.exe" -v backend\tests

# Verify clean Alembic migration from scratch on a temporary SQLite DB (from backend/)
Push-Location backend
$env:DATABASE_URL="sqlite+aiosqlite:///./scratch_migration_check.db"
& ".\.venv\Scripts\alembic.exe" upgrade head
Remove-Item .\scratch_migration_check.db -ErrorAction SilentlyContinue
Pop-Location
```

---

## 4. Optional Customer Mobile App (`mobile/`)

```powershell
cd mobile
npm install
# Point API_BASE_URL in mobile/src/api/client.ts (or EXPO_PUBLIC_API_URL) to your backend
npx expo start
```

---

## 5. Switching Local Development to PostgreSQL

1. Create a PostgreSQL database and user:
   ```sql
   CREATE USER chargersetu WITH PASSWORD 'change_me_strong_password';
   CREATE DATABASE chargersetu OWNER chargersetu;
   ```
2. Set `DATABASE_URL` in `backend/.env`:
   ```env
   DATABASE_URL=postgresql+asyncpg://chargersetu:change_me_strong_password@localhost:5432/chargersetu
   ```
3. Apply migrations (from `backend/`):
   ```bash
   cd backend && alembic upgrade head
   ```

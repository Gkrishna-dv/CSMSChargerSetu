# Third-Party Licences

This document is an engineering inventory of third-party components and is not legal advice. **No reference-project source code was copied into ChargerSetu.** All new backend, frontend, OCPI, and mobile code was authored originally for ChargerSetu.

## 1. Direct Backend Dependencies (`backend/requirements.txt`)
| Package | Licence | Purpose |
|---|---|---|
| `fastapi`, `sqlalchemy`, `aiosqlite`, `pydantic-settings`, `pwdlib`, `argon2-cffi`, `alembic` | MIT | Web framework, async ORM, migrations, configuration, Argon2 password hashing |
| `uvicorn`, `websockets`, `httpx` | BSD-3-Clause | ASGI server, WebSocket protocol, async HTTP client (Meta WhatsApp / Razorpay) |
| `python-multipart`, `asyncpg`, `asyncmy` | Apache-2.0 | Multipart form parsing, PostgreSQL async driver, MySQL async driver |

*Test-only dependencies (excluded from production Docker image):* `pytest` (MIT), `pytest-asyncio` (Apache-2.0).

## 2. Direct Frontend Dependencies (`frontend/package.json`)
| Package | Licence | Purpose |
|---|---|---|
| `react`, `react-dom` (19.3.1), `react-router-dom` (7.18.6) | MIT | SPA UI & routing |
| `vite` (6.4.6), `@vitejs/plugin-react` (4.7.0), `@tailwindcss/vite` (4.3.5) | MIT | Bundler & styling |
| `recharts` (2.15.4), `jspdf` (3.0.4), `@types/*` | MIT | Charts & PDF export |
| `typescript` (5.9.3) | Apache-2.0 | Static typing |
| `lucide-react` (0.468.0), `qrcode.react` (4.2.0) | ISC | Icons & QR code rendering |
| `leaflet` (1.9.4) | BSD-2-Clause | Interactive network map |
| ~~`react-leaflet` (5.0.0)~~ | ~~Hippocratic-2.1~~ | **Removed in Step 2** — `NetworkMap.tsx` rewritten directly on `leaflet` (`BSD-2-Clause`) |

## 3. Optional Mobile App Dependencies (`mobile/package.json`)
| Package | Licence | Purpose |
|---|---|---|
| `expo`, `expo-status-bar`, `react`, `react-native`, `typescript` | MIT / Apache-2.0 | Original ChargerSetu React Native mobile client |

## 4. Production Infrastructure Images (`docker-compose.prod.yml`)
| Component | Licence |
|---|---|
| PostgreSQL 16 (`postgres:16-alpine`) | PostgreSQL Licence |
| Caddy 2 (`caddy:2-alpine`) | Apache-2.0 |
| Nginx (optional `deploy/nginx.conf`) | 2-clause BSD |
| Python 3.12-slim / Node 22-alpine (build stages) | PSF / MIT |

## 5. External Simulators & Reference Projects (Not Bundled)
| Project | Licence | Usage |
|---|---|---|
| `ocpp-cp-simulator` | Apache-2.0 | Optional external dev/staging OCPP simulator (kept separate from production) |
| `OCPPSimulator` | MIT | Optional external visual OCPP simulator (kept separate from production) |
| Reference repositories audited in Step 1 (`Leads Bot`, `test-tool`, Savekar repos) | Various / Unlicensed | Not copied or bundled; architecture study only |

## 6. Legal & Compliance Items Requiring Owner Review Before Commercial Launch
1. **Map Tiles**: `NetworkMap.tsx` uses Esri public tile URLs without an API key; verify commercial licensing terms or switch to a commercially licensed tile provider / self-hosted OpenStreetMap tile server.
2. **Brand Assets**: Confirm ownership/usage rights for `chargersetu-logo.png`.
3. **Personal / Legacy Seed Data**: Hardcoded personal phone numbers and GSTIN were removed from `backend/app/api/v1/settings.py`, `backend/app/api/v1/ai_assistant.py`, and `frontend/src/config/app.config.ts` in Step 5. Audit any remaining legacy seed/TODO files before external distribution.
4. **Repository Licence**: Add a root `LICENSE` file stating ChargerSetu's proprietary or open-source terms.

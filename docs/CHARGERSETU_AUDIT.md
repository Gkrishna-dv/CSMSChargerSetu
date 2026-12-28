# ChargerSetu Audit (Step 1)

Audit date: 25 December 2026. Audited: `ChargerSetu-payment-methods-update` (97 files, about 5,900 lines including the lockfile). No application code was changed.

**Evidence labels:** [RUN] reproduced by running a scratch copy. [CODE] found by reading the source; not executed.

## 1. Verdict
ChargerSetu is a UI prototype with a working authentication layer and many backend CRUD routes. It is **not ready for real chargers or real money**. The charging journey (QR → pay → start → meter → stop → bill) does not work end to end.

## 2. Folder structure
```
backend/app/
  main.py                 app, CORS, startup schema patching, SPA serving
  core/                   config, database, security
  models/                 auth, charger, commerce, partner, session, station, team, upgrade
  schemas/                Pydantic request models (__init__.py, upgrade.py)
  api/v1/                 auth, public, router + 13 protected modules + upgrade
  ocpp/                   handlers (WebSockets), manager, simulator (unused)
  services/               power_sharing
  seed/                   seed_data (never called)
frontend/src/
  App.tsx                 shell, routes, QR landing page, AI drawer
  auth/  config/  core/  data/
  features/               analytics, ocpp, public, settings, shared
scripts/                  dev.sh, preview.sh
Dockerfile, README.md, TODO.md, plan.md, other notes
```
There is no test directory, migration tool, CI configuration or LICENSE file.

## 3. Critical findings
| ID | Finding | Evidence |
|----|---------|----------|
| C1 | **Anyone can mark a payment as paid.** `POST /public/payment-orders/{id}/verify` needs no login and contacts no gateway. It then sends `RemoteStartTransaction`. An order of ₹1 was accepted and marked Paid. | [RUN] |
| C2 | **The charger WebSocket has no authentication.** An unknown ID was Accepted at boot. A second connection with a known ID replaces the real charger's socket. | [RUN] unknown ID; [CODE] replacement |
| C3 | **Any employee can call admin-level APIs**, including OCPP Hard Reset, settings, partners, EV approval and firmware approval. Only team and user routes require admin. | [RUN] OCPP, settings, partners |
| C4 | **QR journey is broken twice.** `GET /public/chargers/{id}` and `POST /public/whatsapp/start` return 500 because `settings.whatsapp_business_number` does not exist. Separately, `QrLandingPage` calls `useParams()` outside `<Routes>`, so the charger ID is empty. | [RUN] |
| C5 | **TypeScript build fails** with 4 errors, so `pnpm build` and the Docker build (`tsc -b && vite build`) fail. `vite build` alone succeeds. | [RUN] tsc; Docker not run |
| C6 | **PostgreSQL does not work as shipped.** `asyncpg` is missing from requirements and the URL rewriting described in README does not exist. The default database is SQLite. | [RUN] |
| C7 | **On PostgreSQL, the first station cannot be created** (500). `Station.partner_id` defaults to 1 and no partner exists. SQLite hides this because it does not enforce the foreign key. | [RUN] |

## 4. API endpoints
See the table in Appendix A, generated from the running app. WebSockets: `/ws/ocpp/{charger_id}` (no auth) and `/ws/dashboard` (cookie + single-use ticket).

Missing or mismatched:
- `PATCH /auth/me` is called by the UI but does not exist (405). [RUN]
- The UI edits employees with name, username, password and permissions; the API accepts only `is_active`. [CODE]
- No delete for partners, stations, chargers, RFID users or tariffs. No ticket update or assignment. No remote-stop workflow tied to a session. No payment webhook or Meta WhatsApp webhook. [CODE]
- Several routes accept an untyped `dict`, so input is not validated. [CODE]

## 5. Database models and relationships
33 tables across 8 model files.

| Area | Tables | Declared foreign keys |
|------|--------|-----------------------|
| Partner | partners, bank_kyc, whatsapp_alert_numbers | bank_kyc and alert numbers → partners |
| Network | stations, chargers, connectors | station → partner; charger → station; connector → charger |
| Events | ocpp_logs, status_incidents, firmware_files | none |
| Charging | charging_sessions, tariffs, rfid_users, maintenance_tickets | session → station only |
| Commerce | payment_orders, driver_wallets, wallet_transactions, whatsapp_templates, message_logs | wallet_transactions → wallet |
| Team | roles, team_members, notification_settings, receipt_settings | member → role |
| Auth | user_accounts, auth_sessions, auth_login_throttles, auth_websocket_tickets | session → user; ticket → session |
| Upgrade | ev_vehicles, ev_specification_sources, ev_discovery_records, charger_capabilities, power_allocations, firmware_jobs, firmware_status_events | source and discovery → vehicle; capability → charger; job → firmware file; event → job |

Problems [CODE]:
- Money and energy are `Float`. Timestamps are mostly strings.
- Sessions, payments, logs and tariffs lack foreign keys to chargers. Tariffs are not linked to any charger.
- Schema changes are hand-written `ALTER TABLE` statements at startup; no Alembic.
- The startup patch adds `user_accounts.permissions_json`, but the model has no such field.
- Unused or never written: `ocpp_logs`, `status_incidents`, `wallet_transactions`, `firmware_status_events`.
- No multi-tenant scoping: every user sees all partners' data.

## 6. OCPP 1.6J implementation
Hand-written JSON framing in about 160 lines; the `ocpp` Python library is not used.

| Item | State |
|------|-------|
| `ocpp1.6` subprotocol negotiation | Missing; some chargers will refuse to connect [CODE] |
| BootNotification, Heartbeat | Answered, nothing stored; interval fixed at 60 |
| Authorize | Returns `{}`, which is invalid [RUN] |
| StartTransaction | Accepts any tag; no session created |
| StopTransaction | No session update or billing; response wrongly includes `transactionId` [RUN] |
| StatusNotification, MeterValues | Acknowledged and discarded |
| Unknown actions | Return `{}` instead of CALLERROR `NotImplemented` |
| Charger status, last seen, energy | Never updated from OCPP |
| OCPP logs | Never written to the database [RUN] |
| CSMS → charger calls | Work with a 5 s timeout; reply is not checked against the sending charger |
| Connection registry | In memory: one worker only; `manager.logs` grows without limit |
| Remote start | Connector fixed at 1; mobile number used as `idTag` (OCPP limit is 20 characters) |

The session is marked "Charging" on RemoteStart acceptance, before any StartTransaction.

## 7. Authentication and authorisation
Good: Argon2 password hashing, hashed opaque session tokens, HttpOnly + Secure cookies, CSRF checks, login and setup throttling, one-time first-admin setup, single-use dashboard WebSocket ticket. Keep these.

Problems:
- C3 above. There is no server-side permission system.
- Employee permissions chosen in the UI are ignored and never returned. An employee then fails every UI permission check, and `/analytics` redirects to itself. [RUN] not returned; [CODE] UI effect
- Two unrelated team systems: `user_accounts` (login) and `team_members`/`roles` (no effect).
- `require_authenticated` and `require_admin` are defined twice.
- `SameSite=None` cookies rely entirely on the CSRF token; review before deployment.

## 8. Payment, QR and WhatsApp
- **Payment:** demo only. Price for time billing is `max(10, minutes × 2)`; amount billing ignores tariff and GST. No signature check, webhook, refund, wallet debit, receipt or invoice. Nothing stops charging when the paid amount or time is used up. [CODE]
- **QR:** broken (C4). Charger detail uses a hard-coded `csms.chargersetu.com` address while the sticker list uses the current origin. [CODE]
- **WhatsApp:** `/whatsapp/send` only writes a log row. No Meta API call or webhook. Templates come from seed data that is never loaded. [CODE]
- **Complaints:** work as a route, but the uploaded attachment is discarded (only its name is kept) and there is no rate limit or size limit. [CODE]
- **Roaming:** a label and partner name only; there is no OCPI.

## 9. EV compatibility, power allocation, firmware
**EV compatibility** [CODE]: variant catalogue with sources and a review queue. No check against a charger or connector. Any employee can add a record as already approved. Voltage limits are dropped on discovery approval and omitted from the list response. No frontend screen.

**Power allocation** [CODE]: a pure calculation with stale-telemetry blocking, which is a sound base. But telemetry and gun limits come from the caller, not the charger; `cabinet_max_power_kw` is stored and never applied; no `SetChargingProfile` is sent. No frontend screen.

**Firmware** [CODE]: the uploaded file is discarded. `UpdateFirmware` sends a bare filename where a download URL is required. `scheduled_at` is ignored and `FirmwareStatusNotification` does not update the job. The UI upload buttons only change local screen state.

## 10. Frontend
- Lists for stations, chargers, sessions, tariffs, RFID, tickets, partners and wallets **do not load from the API**. They show browser `localStorage` rows, so data disappears on another device. [CODE]
- When a create call fails, the row is still saved locally and reported as saved. This hides errors. [CODE]
- Analytics fetches revenue and session counts only; most other figures are fixed zeros. [CODE]
- The live dashboard socket client is never used. [CODE]
- Station options in the charger form are hard-coded IDs 1 and 2. [CODE]
- Detail pages show placeholders for most fields. [CODE]
- Main JavaScript bundle is 1.39 MB. [RUN]

## 11. Duplicate, dead and inconsistent items
- `seed_data.py`, `ocpp/simulator.py`, `openDashboardSocket`, and settings for GST, heartbeat, WhatsApp and Razorpay are unused.
- README, plan.md and the code disagree on the database (PostgreSQL, SQLite, MySQL).
- TODO.md has every item unchecked and asks for both demo figures and an empty startup.
- `app.config.ts` points to an external logo host and is separate from `src/config/app.config.ts`.

## 12. Security and privacy notes
- Partner passwords are stored and returned in plain text; the UI says they are emailed, but no email is sent. [CODE]
- Bank account numbers and PAN are stored unencrypted. [CODE]
- Phone numbers and driver names that look like real people's are hard-coded in settings defaults, seed data and TODO.md. Remove them unless you have permission. [CODE]

## 13. Not tested
Browser click-through, real charger hardware, simulators connected to ChargerSetu, Docker build, mobile app build, load testing and a penetration test.

## Appendix A: HTTP endpoints (63 operations)

| Method | Path | Access |
|---|---|---|
| GET | `/api/v1/auth/status` | Public |
| POST | `/api/v1/auth/setup` | Public |
| POST | `/api/v1/auth/login` | Public |
| GET | `/api/v1/auth/me` | Any signed-in user |
| POST | `/api/v1/auth/ws-ticket` | Any signed-in user |
| POST | `/api/v1/auth/logout` | Any signed-in user |
| GET | `/api/v1/auth/users` | Admin |
| POST | `/api/v1/auth/users` | Admin |
| PATCH | `/api/v1/auth/users/{user_id}` | Admin |
| GET | `/api/v1/public/chargers/{charger_id}` | Public |
| POST | `/api/v1/public/whatsapp/start` | Public |
| POST | `/api/v1/public/payment-orders` | Public |
| POST | `/api/v1/public/payment-orders/{order_id}/verify` | Public |
| POST | `/api/v1/public/complaints` | Public |
| GET | `/api/v1/analytics/summary` | Any signed-in user |
| GET | `/api/v1/analytics/top-stations` | Any signed-in user |
| GET | `/api/v1/partners` | Any signed-in user |
| POST | `/api/v1/partners` | Any signed-in user |
| GET | `/api/v1/stations` | Any signed-in user |
| POST | `/api/v1/stations` | Any signed-in user |
| GET | `/api/v1/stations/{station_id}` | Any signed-in user |
| PUT | `/api/v1/stations/{station_id}` | Any signed-in user |
| GET | `/api/v1/chargers` | Any signed-in user |
| POST | `/api/v1/chargers` | Any signed-in user |
| GET | `/api/v1/chargers/{charger_id}` | Any signed-in user |
| PUT | `/api/v1/chargers/{charger_id}` | Any signed-in user |
| POST | `/api/v1/chargers/{charger_id}/firmware` | Any signed-in user |
| GET | `/api/v1/sessions` | Any signed-in user |
| GET | `/api/v1/tariffs` | Any signed-in user |
| POST | `/api/v1/tariffs` | Any signed-in user |
| POST | `/api/v1/ocpp/execute` | Any signed-in user |
| GET | `/api/v1/rfid` | Any signed-in user |
| POST | `/api/v1/rfid` | Any signed-in user |
| GET | `/api/v1/tickets` | Any signed-in user |
| POST | `/api/v1/tickets` | Any signed-in user |
| GET | `/api/v1/tickets/counts` | Any signed-in user |
| DELETE | `/api/v1/tickets/{ticket_id}` | Any signed-in user |
| GET | `/api/v1/whatsapp/templates` | Any signed-in user |
| POST | `/api/v1/whatsapp/send` | Any signed-in user |
| GET | `/api/v1/wallets` | Any signed-in user |
| GET | `/api/v1/wallets/summary` | Any signed-in user |
| GET | `/api/v1/team/members` | Admin |
| POST | `/api/v1/team/members` | Admin |
| GET | `/api/v1/team/roles` | Admin |
| POST | `/api/v1/team/roles` | Admin |
| PUT | `/api/v1/team/roles/{role_id}` | Admin |
| DELETE | `/api/v1/team/roles/{role_id}` | Admin |
| GET | `/api/v1/settings` | Any signed-in user |
| PUT | `/api/v1/settings` | Any signed-in user |
| POST | `/api/v1/ai/chat` | Any signed-in user |
| GET | `/api/v1/upgrade/ev-compatibility` | Any signed-in user |
| POST | `/api/v1/upgrade/ev-compatibility` | Any signed-in user |
| POST | `/api/v1/upgrade/discovery` | Any signed-in user |
| GET | `/api/v1/upgrade/discovery` | Any signed-in user |
| POST | `/api/v1/upgrade/discovery/{record_id}/review` | Any signed-in user |
| PUT | `/api/v1/upgrade/chargers/{charger_id}/capability` | Any signed-in user |
| POST | `/api/v1/upgrade/power-allocation/calculate` | Any signed-in user |
| GET | `/api/v1/upgrade/chargers/{charger_id}/power-allocation` | Any signed-in user |
| POST | `/api/v1/upgrade/chargers/{charger_id}/firmware-jobs` | Any signed-in user |
| POST | `/api/v1/upgrade/firmware-jobs/{job_id}/approve` | Any signed-in user |
| GET | `/api/v1/upgrade/firmware-jobs` | Any signed-in user |
| GET | `/_app/health` | Public |
| GET | `/health` | Public |

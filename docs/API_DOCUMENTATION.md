# ChargerSetu API Documentation

Base URL (local): `http://localhost:8000`
Base URL (production): `https://<your-domain>`

## 1. Authentication & Security Model

- **Admin / Operator / Partner Web Sessions**: `HttpOnly`, `Secure` (configurable via `COOKIE_SECURE`), `SameSite=Lax` session cookie (`chargersetu_session`). Every mutating request (`POST`, `PUT`, `PATCH`, `DELETE`) requires the `X-CSRF-Token` header returned on `/api/v1/auth/login`, `/api/v1/auth/setup`, or `/api/v1/auth/me`.
- **RBAC**: Protected routes enforce granular server-side permissions via `require_permission(...)` (e.g. `stations.manage`, `chargers.manage`, `ocpp.execute`, `rfid.manage`, `settings.manage`, `tickets.manage`, `analytics.read`, `partners.manage`, `payments.manage`). Admin role (`admin`) holds full access.
- **Mobile Customer API**: `Authorization: Bearer <token>` returned by `/api/v1/mobile/auth/register` or `/api/v1/mobile/auth/login`.
- **OCPP 1.6J WebSocket**: Subprotocol `ocpp1.6` + optional/required HTTP Basic Auth (`charger_id:password`, verified with Argon2).
- **OCPI 2.2.1 Roaming**: `Authorization: Token <ocpi_token>` against verified `OcpiPartner` records.
- **Webhooks**: Cryptographic HMAC-SHA256 signature validation (`X-Razorpay-Signature` for payments, `X-Hub-Signature-256` for Meta WhatsApp).

---

## 2. Health & Observability

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | Public | Liveness probe (`status: ok`) |
| `GET` | `/health/ready` | Public | Readiness probe: verifies DB (`SELECT 1`), connected OCPP chargers, active sessions, payment gateway mode, WhatsApp status, watchdog status |
| `GET` | `/metrics` | Public | Operational JSON metrics (connected chargers, active sessions, log buffer depth, uptime, watchdog state) |

---

## 3. Auth & Account Management (`/api/v1/auth`)

| Method | Path | Permission | Description |
|---|---|---|---|
| `GET` | `/api/v1/auth/status` | Public | Reports whether initial admin setup is required |
| `POST` | `/api/v1/auth/setup` | Public (one-time) | Creates initial admin account using `ADMIN_SETUP_CODE` |
| `POST` | `/api/v1/auth/login` | Public (rate-limited) | Authenticates user, sets session cookie, returns user + `csrf_token` |
| `POST` | `/api/v1/auth/logout` | Session | Clears session cookie and revokes token |
| `GET` | `/api/v1/auth/me` | Session | Returns current authenticated user, permissions, and `csrf_token` |
| `PATCH` | `/api/v1/auth/me` | Session + CSRF | Updates own profile (`full_name`, password change) |
| `GET` | `/api/v1/auth/users` | Admin | Lists staff accounts and permission sets |
| `POST` | `/api/v1/auth/users` | Admin + CSRF | Creates staff user with explicit `permissions[]` |
| `PATCH` | `/api/v1/auth/users/{id}` | Admin + CSRF | Updates staff permissions, status, or profile |

---

## 4. Stations, Chargers, Monitoring & RFID

| Method | Path | Permission | Description |
|---|---|---|---|
| `GET` / `POST` | `/api/v1/stations` | `stations.read` / `stations.manage` | List or register charging stations (including `grid_limit_kw`, coordinates, tariff/partner links) |
| `GET` / `PUT` / `DELETE` | `/api/v1/stations/{id}` | `stations.read` / `stations.manage` | Read, update, or delete station |
| `GET` / `POST` | `/api/v1/chargers` | `chargers.read` / `chargers.manage` | List or register chargers with connectors, OCPP credentials, capabilities |
| `GET` / `PUT` / `DELETE` | `/api/v1/chargers/{id}` | `chargers.read` / `chargers.manage` | Charger details, configuration update, deletion |
| `POST` | `/api/v1/chargers/{id}/credentials` | `chargers.manage` | Rotate OCPP HTTP Basic Auth password (Argon2 hashed) |
| `PUT` | `/api/v1/chargers/{id}/connectors/{connector_id}` | `chargers.manage` | Update connector type, max power/voltage/current, cable limit |
| `GET` | `/api/v1/monitoring/overview` | `analytics.read` | Live online/offline fleet metrics, active sessions, fault count |
| `GET` | `/api/v1/monitoring/chargers/{charger_id}/telemetry` | `analytics.read` | Historical `TelemetrySample` series (V, A, W, Wh, SoC, Temp) |
| `GET` | `/api/v1/monitoring/chargers/{charger_id}/connections` | `analytics.read` | `ChargerConnectionEvent` connect/disconnect/timeout audit log |
| `GET` / `POST` | `/api/v1/monitoring/incidents` / `/{id}/resolve` | `chargers.read` / `chargers.manage` | Fault/error status incidents and operator resolution |
| `GET` / `POST` / `PATCH` / `DELETE` | `/api/v1/rfid` | `rfid.manage` | Register RFID tags, map customer refs, block/unblock, expiry |
| `POST` | `/api/v1/rfid/authorize-test` | `rfid.manage` | Validate RFID tag authorization rules without starting a session |

---

## 5. OCPP 1.6J Operations & WebSockets

| Method / Protocol | Path | Permission / Auth | Description |
|---|---|---|---|
| `WS` | `/ws/ocpp/{charger_id}` | `ocpp1.6` + Basic Auth | Live OCPP 1.6J charger WebSocket connection |
| `WS` | `/ws/dashboard` | Session cookie | Live dashboard event stream (status, telemetry, faults, sessions) |
| `GET` | `/api/v1/ocpp/connected` | `chargers.read` | Currently connected chargers with last heartbeat & communication |
| `GET` | `/api/v1/ocpp/logs` | `chargers.read` | Persistent OCPP frame logs (`CALL`, `CALLRESULT`, `CALLERROR`) |
| `GET` | `/api/v1/ocpp/commands` | `chargers.read` | Audit log of remote OCPP commands & confirmed device responses |
| `POST` | `/api/v1/ocpp/execute` | `ocpp.execute` | Execute validated remote command; waits for actual charger response |
| `POST` | `/api/v1/ocpp/chargers/{charger_id}/{action}` | `ocpp.execute` | Dedicated endpoints for `remote-start`, `remote-stop`, `reset`, `unlock-connector`, `change-availability`, `get-configuration`, `change-configuration`, `trigger-message` |

---

## 6. EV Intelligence, Power Allocation, Firmware & Capabilities (`/api/v1/upgrade`)

| Method | Path | Permission | Description |
|---|---|---|---|
| `POST` | `/api/v1/upgrade/power-allocation/calculate` | `chargers.manage` | Calculate dual-gun power allocation and optionally push OCPP `SetChargingProfile` |
| `GET` | `/api/v1/upgrade/power-allocation/history` | `chargers.read` | Historical power allocation & profile acceptance records |
| `GET` / `POST` | `/api/v1/upgrade/ev-compatibility` | `chargers.read` / `chargers.manage` | Search/filter EV specs; register variants (non-admin stays `pending`) |
| `POST` | `/api/v1/upgrade/ev-compatibility/{id}/approve` | Admin | Approve EV specification and record version snapshot |
| `GET` | `/api/v1/upgrade/ev-compatibility/{id}/versions` | `chargers.read` | Specification version audit history |
| `POST` | `/api/v1/upgrade/ev-compatibility/check` | `chargers.read` | Check vehicle compatibility against a charger's electrical/connector profile |
| `GET` / `POST` | `/api/v1/upgrade/ev-sync-sources` | `chargers.manage` | Register/stage authorized EV data-source sync feeds |
| `GET` / `POST` | `/api/v1/upgrade/firmware-files` | `chargers.read` / `chargers.manage` | List or upload firmware binaries (SHA-256 verified, authorized source) |
| `POST` | `/api/v1/upgrade/firmware-files/{id}/approve` | Admin | Approve firmware binary prior to deployment |
| `GET` | `/api/v1/upgrade/firmware-files/{id}/download` | Signed token | Secure firmware download URL for OCPP `UpdateFirmware` |
| `GET` / `POST` | `/api/v1/upgrade/firmware-jobs` | `chargers.read` / `ocpp.execute` | List or dispatch OCPP `UpdateFirmware` jobs |
| `GET` / `POST` / `PUT` | `/api/v1/upgrade/capabilities` | `chargers.read` / `chargers.manage` | Manage charger model hardware capability profiles |

---

## 7. Payments, Wallets, QR, WhatsApp, Tariffs, Billing & Partners

| Method | Path | Permission / Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/payments/orders` & `/reconciliation` | `payments.manage` | Payment order list and gateway/wallet reconciliation summary |
| `POST` | `/api/v1/payments/orders/{id}/refund` | `payments.manage` | Issue verified refund (wallet credit or gateway refund record) |
| `POST` | `/api/v1/webhooks/razorpay` | HMAC `X-Razorpay-Signature` | Payment gateway webhook processor |
| `GET` / `POST` | `/api/v1/wallets` & `/{id}/topup` & `/{id}/debit` | `payments.manage` | Customer wallets and ledgered transactions |
| `GET` | `/api/v1/public/chargers/{charger_id}` | Public | QR landing metadata, live connector availability, pricing |
| `POST` | `/api/v1/public/payment-orders` | Public (rate-limited) | Create payment order (UPI / GPay / PhonePe / Paytm / BHIM / Card / NetBanking / Wallet) |
| `POST` | `/api/v1/public/payment-orders/{id}/verify` | Public | Verify HMAC payment signature and initiate charging session |
| `GET` / `POST` | `/api/v1/public/sessions/{id}` & `/{id}/stop` | Session token | App-free live QR session status and remote stop |
| `POST` | `/api/v1/public/complaints` | Public (rate-limited) | Customer complaint submission (attachment capped at 5 MiB) |
| `GET` / `POST` | `/api/v1/webhooks/whatsapp` | Meta verify / HMAC | WhatsApp Cloud API verification & inbound QR/status webhook |
| `GET` / `POST` | `/api/v1/whatsapp/templates` & `/send` | `settings.manage` | Template registry and honest Meta Cloud API message dispatch |
| `GET` / `POST` | `/api/v1/upi/sessions`, `/tariffs`, `/schedules`, `/invoices` | `analytics.read` / `payments.manage` | Charging sessions, recovery, tariffs, time-of-day schedules, GST invoices |
| `GET` / `POST` | `/api/v1/customers` & `/{id}/summary` | `analytics.read` / `rfid.manage` | Customer profiles, RFID links, sessions, wallets, invoices |
| `GET` / `POST` | `/api/v1/partners`, `/{id}/verify`, `/{id}/report`, `/settlements` | `partners.manage` | CPO partners, verification gate, commissions, revenue share, settlements |
| `GET` | `/api/v1/analytics/overview` & `/revenue-breakdown` | `analytics.read` | Real DB-backed KPIs, utilization, revenue & tax analytics |
| `GET` / `PUT` | `/api/v1/settings` | `settings.manage` | System notification settings |
| `GET` / `POST` / `PATCH` | `/api/v1/tickets` | `tickets.manage` | Support tickets & complaint workflow |
| `POST` | `/api/v1/ai/query` | `analytics.read` | Real DB-backed operational assistant |

---

## 8. Customer Mobile API (`/api/v1/mobile`) & OCPI 2.2.1 (`/ocpi`)

- **Mobile API (`/api/v1/mobile/*`)**: `POST /auth/register`, `POST /auth/login` (rate-limited), `GET /profile`, `GET /stations/nearby` (Haversine distance), `GET /qr/{charger_id}`, `GET /wallet`, `POST /sessions/start`, `POST /sessions/{id}/stop`, `GET /sessions`.
- **OCPI 2.2.1 (`/ocpi/*`)**: `GET /ocpi/versions`, `GET /ocpi/2.2.1/locations`, `GET /ocpi/2.2.1/tariffs`, `GET /ocpi/2.2.1/tokens`, `GET /ocpi/2.2.1/sessions`, `GET /ocpi/2.2.1/cdrs`, plus admin partner registration under `/api/v1/ocpi/partners` (always marks `operational: false` until interoperability certification is recorded).

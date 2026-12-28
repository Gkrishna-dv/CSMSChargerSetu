# ChargerSetu Security Audit & Hardening Report

## 1. Security Controls Verified & Implemented

| Control Area | Implementation | Status |
|---|---|---|
| **Password Storage** | Argon2id via `pwdlib[argon2]` for staff (`UserAccount`), CPO partners (`Partner`), mobile customers (`CustomerProfile`), and OCPP charger credentials (`Charger.ocpp_password_hash`). | Implemented & Tested |
| **Web Session Cookies** | `HttpOnly`, `Secure` (default `True` via `COOKIE_SECURE`), `SameSite=Lax` (hardened from `None` in Step 5). | Implemented & Tested |
| **CSRF Protection** | Mandatory `X-CSRF-Token` validation on all mutating cookie-authenticated endpoints (`POST`/`PUT`/`PATCH`/`DELETE`), verified returning `403` when absent. | Implemented & Tested |
| **Server-Side RBAC** | Granular `require_permission(...)` enforced on Stations, Chargers, OCPP, RFID, Settings (`settings.manage`), Tickets (`tickets.manage`), AI Assistant (`analytics.read`), Payments, Partners, and EV/Firmware admin approvals. Non-admin EV submissions are forced to `source_status='pending'`. | Implemented & Tested |
| **Charger & WebSocket Security** | Pre-registered charger allowlist, disabled-charger rejection, strict `ocpp1.6` subprotocol negotiation, Argon2 HTTP Basic Auth verification, strict OCPP frame parsing, and correlation ID binding to `charger_id`. | Implemented & Tested |
| **API Rate Limiting** | `SecurityAndRateLimitMiddleware` enforces sliding-window per-IP rate limiting (`RATE_LIMIT_PER_MINUTE`, HTTP `429`) on sensitive auth, public payment order, and complaint endpoints. | Implemented & Tested |
| **HTTP Security Headers** | Sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `X-Response-Time-Ms`. | Implemented & Tested |
| **Input & Upload Validation** | Pydantic v2 request validation, firmware extension/size/SHA-256 verification, and 5 MiB attachment cap (`413`) on `/api/v1/public/complaints`. | Implemented & Tested |
| **Payment Webhook & Signature Security** | Strict HMAC-SHA256 verification on payment verification (`/public/payment-orders/{id}/verify`) and Razorpay webhook (`X-Razorpay-Signature`). Unverified orders are rejected (`403`) and never marked paid. Sandbox and production modes strictly separated. | Implemented & Tested |
| **WhatsApp Webhook Security** | Meta Cloud API `hub.verify_token` challenge check and `X-Hub-Signature-256` HMAC validation. Never fabricates delivery receipts when unconfigured. | Implemented & Tested |
| **Firmware Integrity & Governance** | SHA-256 checksum recorded on upload and verified; authorized-source requirement; admin approval gate before OCPP `UpdateFirmware` dispatch; signed token download URL; dedicated `FIRMWARE_STORAGE_DIR`. | Implemented & Tested |
| **Audit Trails** | Persistent `ocpp_logs`, `ocpp_commands`, `charger_connection_events`, `status_incidents`, `power_allocation_logs`, `ev_vehicle_versions`, `wallet_transactions`, `refund_records`, and structured request/latency logs. | Implemented & Tested |
| **PII & Hardcoded Secret Removal** | Removed hardcoded personal phone numbers (`9904940009`), hardcoded GSTIN, and fabricated AI demo station data from `settings.py`, `ai_assistant.py`, and `app.config.ts`. Secrets loaded exclusively from environment variables (`.env`). | Implemented & Tested |
| **Container Hardening** | Multi-stage `Dockerfile` runs as non-root user `chargersetu`, strips tests and simulators from runtime image. | Implemented |

## 2. Findings Remediated During Step 5 Audit

1. **Over-permissive Cookie SameSite Policy (Medium)** — `SameSite=None` was relaxed unnecessarily; hardened to `SameSite=Lax` with `COOKIE_SECURE=True` default in `backend/app/core/config.py` and `backend/app/api/v1/auth.py`.
2. **Missing RBAC on Settings, Tickets & AI Assistant (High)** — Added `require_permission('settings.manage')`, `require_permission('tickets.manage')`, and `require_permission('analytics.read')`.
3. **Privilege Escalation on EV Pre-Approval (Medium)** — Non-admin staff posting `is_authorized=True` could previously pre-approve EV records; restricted direct approval to `user.role == 'admin'` in `backend/app/api/v1/upgrade.py`.
4. **Hardcoded Personal Phone Numbers & GSTIN (Medium)** — Cleared default recipient phone numbers in `settings.py` and personal contact/GSTIN in `frontend/src/config/app.config.ts`.
5. **Unbounded Public Complaint Uploads (Medium)** — Added 5 MiB strict cap returning HTTP `413` in `backend/app/api/v1/public.py`.
6. **Missing Rate Limiting & Security Headers (Medium)** — Added `SecurityAndRateLimitMiddleware` in `backend/app/core/middleware.py`.

## 3. Remaining Production Security Recommendations (Pending External Infrastructure)

1. **Distributed Rate Limiting**: Current rate limiter is in-memory per process (appropriate for the single-worker OCPP deployment). Migrate to Redis if horizontal scaling is added behind a load balancer.
2. **Field-Level Encryption at Rest**: Encrypt partner bank/KYC/PAN fields and external API secrets using KMS/envelope encryption or PostgreSQL `pgcrypto` before storing live partner KYC documents.
3. **TLS Termination & Mutual TLS / Basic Auth**: Enforce `OCPP_REQUIRE_BASIC_AUTH=true` and `wss://` (TLS 1.2/1.3) for all physical chargers in production.
4. **External Penetration Test & Dependency Audit**: Run automated CVE scans (`pip-audit`, `pnpm audit`) and an independent web/OCPP penetration test prior to public launch.
5. **Secret Rotation**: Replace all sample values in `backend/.env.example` with high-entropy generated secrets managed via a secrets manager (Vault / AWS Secrets Manager / GCP Secret Manager).

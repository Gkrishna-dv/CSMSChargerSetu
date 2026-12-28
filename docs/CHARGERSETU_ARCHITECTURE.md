# ChargerSetu Architecture

## Current
```
Browser (React 19) ── /api/v1 ──> FastAPI ──> SQLite (default) / MySQL path
Charger ── OCPP 1.6J WS ──> in-memory OcppManager (nothing persisted)
QR page ──> public API ──> demo "verify" ──> RemoteStartTransaction
```

## Target (same stack, extended in place)
```
Admin UI ─┐
QR page ──┼─> FastAPI routers ─> services ─> SQLAlchemy ─> PostgreSQL (Alembic)
Meta WhatsApp webhook ─┤            │
Payment webhook ───────┘            ├─ charging (session state machine)
Charger ── wss + credentials ─> OCPP gateway ─┤─ billing (tariff, GST, invoice, ledger)
Dashboard <── live events ────────────────────┴─ notifications (WhatsApp)
Simulators (separate processes, test only) ──> OCPP gateway
```

## Decisions proposed
1. **Keep** React/TS/Vite, FastAPI, SQLAlchemy, PostgreSQL, OCPP 1.6J and the current auth design.
2. **Add** `asyncpg` and Alembic. Baseline migration matches today's schema; later changes are additive.
3. **Move logic into services** so routers and the OCPP gateway share one implementation.
4. **Consider** the MIT-licensed Python `ocpp` library (mobilityhouse) for schema validation behind the existing manager.
5. **One session state machine:** PendingPayment → Paid → Starting → Charging (only on StartTransaction) → Stopping → Completed, with Failed → Refund.
6. **Money** as `Decimal`/`NUMERIC`; energy from meter readings in Wh; timestamps as `timestamptz` (UTC).
7. **Payments:** the server trusts only a signature-verified, idempotent gateway webhook.
8. **Chargers:** pre-registered ID, per-charger secret (Basic Auth over TLS), `ocpp1.6` subprotocol.
9. **One backend worker** until the connection registry is moved to a shared broker.
10. **Permissions** enforced on the server, using the existing permission keys.
11. **Demo behaviour** only behind an explicit setting that is off by default.

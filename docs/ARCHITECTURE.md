# ChargerSetu Architecture

## 1. System Overview

ChargerSetu is an integrated EV Charging Station Management System (CSMS), OCPP 1.6J server, customer charging portal, and partner business platform built on **FastAPI (Python 3.12)**, **React 19 + TypeScript (Vite)**, **PostgreSQL 16 (production) / SQLite (local development)**, and an optional **React Native (Expo)** customer mobile application.

```mermaid
flowchart LR
    subgraph Hardware["EVSE Hardware & Simulators"]
        CP1["OCPP 1.6J Charge Points\n(DC 120 kW Dual-Gun / AC)"]
        SIM["External Simulators\n(ocpp-cp-simulator / OCPPSimulator)"]
    end

    subgraph Edge["TLS & Reverse Proxy (Caddy / Nginx)"]
        TLS["HTTPS (443) & WSS (443)\nLong-Lived WebSocket Proxy"]
    end

    subgraph Backend["ChargerSetu FastAPI Backend (Single Worker)"]
        OCPP["OCPP 1.6J Engine\n/ws/ocpp/{charger_id}\n+ Heartbeat Watchdog"]
        API["REST & Public QR APIs\n/api/v1/*"]
        OCPI["Decoupled OCPI 2.2.1\n/ocpi/* (eMSP/CPO Roaming)"]
        LIVE["Dashboard Live Push\n/ws/dashboard"]
        SVC["Domain Services\nPower Sharing, EV DB, Firmware,\nPayments, WhatsApp, Billing, RFID"]
    end

    subgraph Data["Persistence & Storage"]
        PG["PostgreSQL 16 (asyncpg)\n+ Alembic Migrations (0001-0003)"]
        FW["Firmware Binary Store\n(SHA-256 Verified)"]
    end

    subgraph Clients["Clients & Integrations"]
        WEB["Admin & Partner SPA\n(React 19 + Leaflet + Recharts)"]
        QR["App-Free QR Web Flow\n(/qr/{charger_id})"]
        MOB["Customer Mobile App\n(Expo / React Native)"]
        EXT["External Gateways\nRazorpay & Meta WhatsApp Cloud API"]
    end

    CP1 -->|WSS ocpp1.6| TLS
    SIM -->|WS/WSS ocpp1.6| TLS
    TLS --> OCPP
    WEB --> TLS
    QR --> TLS
    MOB --> TLS
    TLS --> API
    TLS --> LIVE
    TLS --> OCPI

    OCPP --> SVC
    API --> SVC
    OCPI --> PG
    SVC --> PG
    SVC --> FW
    SVC <-->|HTTPS + HMAC Webhooks| EXT
```

## 2. Core Subsystems

### 2.1 OCPP 1.6J Management Engine (`backend/app/ocpp/`)
- **`protocol.py`**: Strict OCPP 1.6J JSON-RPC frame parsing/validation (`CALL=2`, `CALLRESULT=3`, `CALLERROR=4`), remote command payload validation, and `MeterValues` measurand extraction (voltage, current, power, energy, SoC, temperature).
- **`handlers.py`**: WebSocket endpoint `/ws/ocpp/{charger_id}` enforcing `ocpp1.6` subprotocol negotiation, pre-registered charger lookup, disabled-charger blocking, Argon2 HTTP Basic Auth verification (when enabled or when charger password hash is set), and `anyio.CancelScope(shield=True)` disconnect cleanup so abrupt drops always finalize offline state and mark active sessions `Interrupted`.
- **`manager.py`**: Single-process connection registry (`OcppManager`), reconnection superseding, message correlation ID verification bound to `charger_id`, persistent `ocpp_logs` / `ocpp_commands` / `charger_connection_events` / `status_incidents` / `telemetry_samples`, real-time `/ws/dashboard` broadcasts, `FirmwareStatusNotification` job tracking, and a recoverable background heartbeat watchdog (`start_watchdog` / `check_stale_heartbeats`).

### 2.2 Advanced EV Intelligence & Hardware Layer (`backend/app/services/`, `backend/app/api/v1/upgrade.py`)
- **Dual-Gun Power Allocation (`power_sharing.py`)**: Computes safe per-gun kW limits across 120 kW+ dual-gun chargers considering vehicle max power, voltage × current envelope, connector & cable limits, charger cabinet limits, station grid limit (`Station.grid_limit_kw`), thermal derating, live telemetry freshness (stale telemetry forces 0 kW safe block), and hardware capability flags. Dispatches OCPP 1.6J `SetChargingProfile` and marks `profile_applied=true` only after device `Accepted` confirmation.
- **EV Compatibility Database (`ev_service.py`)**: Versioned, deduplicated vehicle specification catalog with approval workflow, authorized data-source sync staging, and compatibility verification against charger electrical/connector capabilities.
- **Firmware Management (`firmware_service.py`)**: Local binary storage (`FIRMWARE_STORAGE_DIR`), extension/size guards, SHA-256 checksum computation & validation, authorized source check, admin approval workflow, token-gated download URLs, OCPP `UpdateFirmware` dispatch, and `FirmwareStatusNotification` lifecycle tracking.
- **Hardware Capabilities (`ChargerCapability`)**: Enforces OCPP version, connector count, max output/voltage/current, Smart Charging, simultaneous gun support, firmware update support, and supported action allowlists before command execution.

### 2.3 Customer Experience, Payments & Business Ecosystem
- **Payments & Wallets (`payment_gateway.py`, `payments.py`, `wallets.py`)**: Configurable gateway supporting UPI (Google Pay, PhonePe, Paytm UPI, BHIM), cards, net banking, and customer wallets with strict sandbox/production separation, HMAC-SHA256 payment & webhook verification, ledgered wallet debits/credits, refunds, and reconciliation.
- **QR-First App-Free Charging (`public.py`, `PaymentFlow.tsx`)**: Unique QR landing pages (`/qr/{charger_id}`), live connector status, verified payment or wallet session start, token-scoped live session telemetry, and remote stop without requiring an app install.
- **WhatsApp Business API (`whatsapp_service.py`, `whatsapp.py`)**: Meta Cloud API v21.0 outbound messaging and HMAC-SHA256 webhook verification (`GET/POST /api/v1/webhooks/whatsapp`). Reports honest `not_configured` status instead of simulating delivery.
- **Tariffs, Billing & GST Invoices (`billing_service.py`, `upi.py`)**: Per-kWh, per-minute, session fee, idle fee with grace minutes, time-of-day schedules, station-scoped pricing, CGST/SGST tax breakdown, and sequential invoice issuance (`CSINV-...`).
- **Customers, Partners & Settlements (`customers.py`, `partners.py`)**: Customer profiles + RFID linking, CPO partner registration & verification gate, station ownership, commission rules, revenue share reporting, and settlement tracking.
- **Decoupled OCPI 2.2.1 Roaming (`backend/app/ocpi/router.py`, `backend/app/models/ocpi.py`)**: Strictly separated from OCPP; exposes `/ocpi/versions`, `/ocpi/2.2.1/*` (locations, tariffs, tokens, sessions, CDRs) and partner registry. Explicitly reports `operational: false` until interoperability testing is passed.
- **Customer Mobile App (`mobile/` + `backend/app/api/v1/mobile.py`)**: Original ChargerSetu React Native (Expo/TypeScript) app connected via secure Bearer-token mobile API adapter.

### 2.4 Frontend SPA (`frontend/`)
- React 19, TypeScript 5.9, Vite 6, Tailwind CSS v4, Recharts, Leaflet (BSD-2-Clause), and jsPDF.
- Single-origin cookie auth with `X-CSRF-Token` double-submit protection and live `/ws/dashboard` event streaming (`useLiveEvents.ts`).

## 3. Deployment Topology Constraint

`OcppManager.chargers` maintains live EVSE WebSocket handles in process memory. Therefore, production deployments **must run a single Uvicorn worker (`--workers 1`)** until a distributed pub/sub command broker (such as Redis Streams or NATS) is introduced for multi-replica routing.

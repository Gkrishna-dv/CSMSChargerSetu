# Reference Project Analysis

References were read selectively (structure, READMEs, licences, key source). None of them was run, so "Yes" means the feature is present in code or documentation, not verified as working.

## Projects
| Project | What it is | Stack | Licence | How to use it |
|---------|------------|-------|---------|---------------|
| OCPP 1.6 CPMS (Savekar) | CSMS backend and web UI | Node, TypeScript, Prisma, PostgreSQL, Next.js | BSD-3-Clause file (badge and package.json say ISC) | Design reference for data model and message handling |
| OCPP 1.6 mobile app (Savekar) | EV driver app | React Native | BSD-3-Clause | Reference for driver journey; a later, separate product |
| ocpp-cp-simulator (shiv3) | Charge-point simulator: browser, CLI, server, scenarios | TypeScript | Apache-2.0 | External test tool; keep separate |
| OCPPSimulator | Browser charge-point simulator | React, TypeScript | MIT | External manual test tool; keep separate |
| Leads Bot | Company lead scraper from data.gov.in into Google Sheets | Node, Apps Script | **None** | Do not reuse code. Not part of charging |
| test-tool (also uploaded) | Multi-charger simulator with device profiles | Python, FastAPI | **None found** | Do not reuse until ownership is confirmed |
| OCPI 2.2.1 EMSP simulator (also uploaded) | Roaming partner simulator | Python, FastAPI | BSD-3-Clause | Only if real OCPI roaming is planned |

## Useful capabilities
**Savekar CPMS:** rejects unknown or disabled chargers on connect; marks charger and connectors offline on disconnect; persists transactions and meter start/stop; Authorize against an RFID table; computes energy and RFID dues; OCPP log table; RemoteStart/Stop, Get/ChangeConfiguration, Reset, Unlock, TriggerMessage; tariff-to-charger assignment; dashboard endpoints.

Do **not** copy its weaknesses: no matching of CALLRESULT to requests (marked TODO), timestamp transaction IDs, a single default tariff for billing, and no per-charger password seen in the connection handler.

**Mobile app:** RFID tag + PIN login, token refresh, charger list, QR entry, remote start/stop, session history. Its `/api/mobile/*` routes were not found in the supplied CPMS, so that backend would have to be designed.

**ocpp-cp-simulator:** the best automated test partner: scripted scenarios, fault and network simulation, reservations, headless CLI. It vendors Open Charge Alliance schemas with its own NOTICE.

**OCPPSimulator:** quick manual Boot / Status / MeterValues / transaction testing.

**test-tool (ideas only):** per-OEM charger profiles, charging curves and vendor error codes are a good checklist for testing.

## Feature comparison
Partial = incomplete, demo only or broken. "—" = not provided.

| Feature | ChargerSetu | Savekar CPMS | Mobile app | cp-simulator | OCPPSimulator |
|---------|-------------|--------------|------------|--------------|---------------|
| Login | Yes | Yes (JWT, refresh) | Yes (RFID + PIN) | — | — |
| Role permissions | Partial | Partial (admin on tariffs) | — | — | — |
| Stations / chargers / connectors | Partial | Yes | View | — | — |
| Charger connection check | — | Partial (ID must exist) | — | Client side | Client side |
| Boot / Heartbeat | Partial | Yes | — | Yes | Yes |
| Authorize / Start / Stop persisted | — | Yes | — | Yes (sends) | Partial |
| MeterValues / Status stored | — | Yes | — | Yes (sends) | Yes (sends) |
| Remote start / stop | Partial (start and manual console) | Yes (no reply matching) | Yes | Receives | Partial |
| Configuration / Reset / Unlock | Partial (console) | Yes | — | Receives | — |
| Smart charging | Partial (calculation only) | — | — | Not reviewed | — |
| Firmware update | Partial | — | — | Not reviewed | — |
| Tariffs | Partial | Yes | View | — | — |
| RFID | Partial (records only) | Yes | Login | Tag input | Tag input |
| Online payment | Partial (demo) | — | UPI deep link | — | — |
| QR start | Partial (broken) | — | Yes | — | — |
| WhatsApp | Partial (log only) | — | — | — | — |
| Invoices / receipts | Partial (settings only) | — | — | — | — |
| Wallets | Partial (read only) | — | — | — | — |
| Tickets / complaints | Partial | — | — | — | — |
| Partners / revenue share | Partial | Not seen | — | — | — |
| EV compatibility | Partial (API only) | — | — | — | — |
| Analytics | Partial | Yes | — | — | — |
| Roaming (OCPI) | Label only | — | — | — | — |

## Reuse rules
1. Re-implement ideas in ChargerSetu's own FastAPI and React code.
2. If any BSD, MIT or Apache code is copied, record the file, source and licence in THIRD_PARTY_LICENSES.md and keep its notice.
3. Copy nothing from Leads Bot or test-tool without permission.
4. Simulators run as separate processes and never ship in the production image.
5. Do not copy logs, keystores or credential files found in the archives (`debug.keystore`, OCPI `test_credentials_log.txt` and logs).

# ChargerSetu OCPP 1.6J Testing Guide

## 1. Important Principle: Keep Simulators Separate from Production

OCPP simulators must **never** be deployed inside the production container image or connected to production billing/payment environments. The production `Dockerfile` excludes `backend/tests/` and all simulator tooling. Always test against an isolated local or staging ChargerSetu instance with `PAYMENT_GATEWAY_MODE=sandbox`.

## 2. Automated Multi-Charger OCPP Test Suite (Included)

ChargerSetu includes an isolated pytest suite that exercises real WebSocket connections against `/ws/ocpp/{charger_id}` using the `ocpp1.6` subprotocol:

```powershell
# From repository root (Windows PowerShell)
& ".\backend\.venv\Scripts\pytest.exe" -v backend\tests
```

### Scenarios Covered Automatically
1. **Device Authentication & Pre-Registration** (`test_csms_ocpp.py`):
   - Rejects unregistered charger IDs.
   - Rejects disabled chargers.
   - Enforces Argon2 HTTP Basic Auth when credentials are configured.
   - Negotiates `ocpp1.6` WebSocket subprotocol.
2. **Full OCPP 1.6J Session Lifecycle** (`test_csms_ocpp.py`):
   - `BootNotification`, `Heartbeat`, `StatusNotification` (including fault incident creation & resolution), `Authorize` (valid/blocked/expired RFID), `StartTransaction`, `MeterValues` (V/A/W/Wh), `DataTransfer`, and `StopTransaction` (verified spec-compliant `.conf` without `transactionId`).
3. **All 8 Remote Operations & Correlation Safety** (`test_csms_ocpp.py`):
   - `RemoteStartTransaction`, `RemoteStopTransaction`, `Reset`, `UnlockConnector`, `ChangeAvailability`, `GetConfiguration`, `ChangeConfiguration`, `TriggerMessage`.
   - Verifies commands wait for genuine `CALLRESULT`/`CALLERROR` and rejects mismatched correlation IDs / malformed frames (`FormationViolation`, `NotImplemented`).
4. **Disconnect, Interrupted Session Recovery & Reconnection Superseding** (`test_csms_ocpp.py`):
   - Abrupt socket drops mark charger offline, log `disconnected`, flag active session `Interrupted`, and allow operator recovery.
   - Duplicate charger connection cleanly supersedes stale socket.
5. **Dual-Gun 120 kW Power Allocation & `SetChargingProfile`** (`test_step3_ev_firmware_power.py`):
   - Simultaneous sessions (e.g., 60 kW + 40 kW on 120 kW cabinet → 20 kW remaining), station grid limits, thermal limits, stale telemetry safe-block (0 kW), and OCPP `SetChargingProfile` acceptance verification.
6. **Firmware Update Lifecycle** (`test_step3_ev_firmware_power.py`):
   - Rejects unapproved/unauthorized/invalid firmware; dispatches `UpdateFirmware`; tracks `FirmwareStatusNotification` (`Downloading` → `Installed` / `InstallationFailed`).
7. **Multi-Station Concurrent Fleet & Heartbeat Timeout Watchdog** (`test_step5_system_security_reliability.py`):
   - 2 stations, 4 simultaneous dual-connector chargers (8 connectors), 4 concurrent charging sessions with live `MeterValues`, `/health/ready` verification, clean stops, and stale heartbeat timeout disconnection.

## 3. Connecting External OCPP 1.6J Simulators

> **Note**: In this workspace session, only `ChargerSetu-final.zip` was uploaded; external `ocpp-cp-simulator` and `OCPPSimulator` repositories were not attached. The instructions below describe how to connect both external tools on your workstation.

### Step 1: Register Charger in ChargerSetu
1. Start ChargerSetu locally (`http://localhost:8000` backend, `http://localhost:5173` frontend).
2. Sign in to the dashboard, create a Station, and register a Charger (e.g., `charger_id = CS-SIM-01`, `power_kw = 120`, `connector_count = 2`).
3. Optionally set an OCPP password in the Charger Detail screen (Basic Auth username = `CS-SIM-01`).
4. Register an active RFID tag (e.g., `TAG-1001`) under **RFID** for `Authorize` / `StartTransaction` tests.

### Step 2: Connect `ocpp-cp-simulator` (CLI / Multi-CP Simulator)
Configure the simulator target URL to:
- Without TLS (local dev): `ws://127.0.0.1:8000/ws/ocpp/CS-SIM-01`
- With TLS (staging): `wss://<staging-domain>/ws/ocpp/CS-SIM-01`
- Subprotocol: `ocpp1.6`
- Basic Auth (if password configured): `CS-SIM-01:<your-ocpp-password>`

Verify in the ChargerSetu dashboard:
- **Chargers** page transitions to `Online` and populates Vendor, Model, Firmware, and `Last Heartbeat`.
- **OCPP Console** displays real-time `BootNotification`, `Heartbeat`, and `StatusNotification` frames.

### Step 3: Connect Visual `OCPPSimulator` (Browser / Desktop UI)
1. Open the visual OCPP 1.6J simulator.
2. Set Central System URL to `ws://127.0.0.1:8000/ws/ocpp/` and Charge Box Identity to `CS-SIM-01` (or full URL `ws://127.0.0.1:8000/ws/ocpp/CS-SIM-01`).
3. Select protocol `ocpp1.6` and connect.
4. Exercise the following manual checklist:
   - Send `BootNotification` → confirm `Accepted` with heartbeat interval.
   - Send `StatusNotification` (`Faulted`, `GroundFailure`) → confirm Fault Notification Bell alerts in ChargerSetu UI.
   - Send `Authorize` (`TAG-1001`) → confirm `Accepted`; block tag in UI and re-test → confirm `Blocked`.
   - Trigger `RemoteStartTransaction`, `GetConfiguration`, `ChangeConfiguration`, `UnlockConnector`, `TriggerMessage`, and `Reset` from ChargerSetu's **OCPP Console** and verify simulator prompts & responses.
   - Kill simulator network abruptly mid-session → verify ChargerSetu marks session `Interrupted` and allows recovery.

## 4. Physical Hardware Validation Gate

Simulated WebSocket tests validate protocol correctness and CSMS state transitions, **not** physical EVSE electrical behavior, thermal derating, PLC/ISO 15118 negotiation, or vendor-specific firmware quirks. Before production rollout, run the checklist above on each physical charger model and record its verified `ChargerCapability` profile.

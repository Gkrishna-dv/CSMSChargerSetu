# ChargerSetu upgrade modules

This incremental upgrade keeps the existing CSMS, PostgreSQL schema, OCPP WebSocket manager, and frontend APIs intact. New tables are created automatically by the existing startup metadata initialization; existing tables and rows are not deleted.

## EV compatibility and discovery

Authenticated endpoints are under `/api/v1/upgrade`:

- `GET /ev-compatibility?status=pending|approved`
- `POST /ev-compatibility`
- `POST /discovery`
- `GET /discovery?state=pending|approved|rejected|conflict`
- `POST /discovery/{record_id}/review`

Vehicle records are variant-specific. Missing technical values remain `null`; they are never inferred. Discovery records stay pending or conflict until an authenticated admin reviews them. Source URL, source version, and source history are retained separately from the vehicle record. Vehicle compatibility data is not vehicle firmware.

## Charger hardware and power sharing

Configure a real charger only after confirming its capability from the charger documentation:

`PUT /api/v1/upgrade/chargers/{charger_id}/capability`

Set `simultaneous_guns_supported` to `false` unless the hardware documentation confirms independent simultaneous output. The calculation endpoint is:

`POST /api/v1/upgrade/power-allocation/calculate`

It allocates active power in kW, not voltage. It considers available cabinet power, site limit, thermal limit, vehicle limit, cable limit, request, and priority. Telemetry older than the configured stale threshold is blocked. Unsupported dual-gun hardware returns zero allocations instead of simulating simultaneous charging. Results are stored in `power_allocations` and are explicitly labelled by telemetry source.

## Firmware workflow

1. Upload a package through the existing charger firmware endpoint.
2. Create an approval job with `POST /chargers/{charger_id}/firmware-jobs`.
3. Approve or reject with `POST /firmware-jobs/{job_id}/approve`.
4. Approval requires configured `UpdateFirmware` support and is blocked during active sessions.
5. The existing OCPP manager dispatches `UpdateFirmware` only after approval. Offline chargers return `NotConnected` without claiming that an update occurred.
6. Firmware and Smart Charging actions are available in the existing OCPP console configuration: `SetChargingProfile`, `ClearChargingProfile`, `GetCompositeSchedule`, `UpdateFirmware`, and `FirmwareStatusNotification`.

Firmware job status is available from `GET /api/v1/upgrade/firmware-jobs`.

## Verification

From the repository root:

```bash
python3 -m compileall -q backend/app
pnpm --filter frontend exec tsc --noEmit
pnpm --filter frontend build
```

The current implementation provides the safety-aware backend and OCPP integration. Real power-module control still requires the charger manufacturer’s documented OCPP/vendor capability; the CSMS deliberately does not claim hardware execution when that capability is unknown.

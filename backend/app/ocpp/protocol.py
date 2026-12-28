"""OCPP 1.6J framing, validation, and payload parsing utilities."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

CALL = 2
CALLRESULT = 3
CALLERROR = 4

SUPPORTED_SUBPROTOCOLS = ('ocpp1.6', 'ocpp1.6j')

VALID_CONNECTOR_STATUSES = {
    'Available',
    'Preparing',
    'Charging',
    'SuspendedEVSE',
    'SuspendedEV',
    'Finishing',
    'Reserved',
    'Unavailable',
    'Faulted',
}

VALID_TRIGGER_MESSAGES = {
    'BootNotification',
    'DiagnosticsStatusNotification',
    'FirmwareStatusNotification',
    'Heartbeat',
    'MeterValues',
    'StatusNotification',
}

VALID_RESET_TYPES = {'Hard', 'Soft'}
VALID_AVAILABILITY_TYPES = {'Operative', 'Inoperative'}

SUPPORTED_CP_ACTIONS = {
    'BootNotification',
    'Heartbeat',
    'StatusNotification',
    'Authorize',
    'StartTransaction',
    'StopTransaction',
    'MeterValues',
    'DataTransfer',
    'FirmwareStatusNotification',
    'DiagnosticsStatusNotification',
}

CORE_REMOTE_ACTIONS = {
    'RemoteStartTransaction',
    'RemoteStopTransaction',
    'Reset',
    'UnlockConnector',
    'ChangeAvailability',
    'GetConfiguration',
    'ChangeConfiguration',
    'TriggerMessage',
}

EXTENDED_REMOTE_ACTIONS = {
    'ClearCache',
    'GetLocalListVersion',
    'SendLocalList',
    'ReserveNow',
    'CancelReservation',
    'UpdateFirmware',
    'GetDiagnostics',
    'SetChargingProfile',
    'ClearChargingProfile',
    'GetCompositeSchedule',
    'DataTransfer',
}

ALLOWED_REMOTE_ACTIONS = CORE_REMOTE_ACTIONS | EXTENDED_REMOTE_ACTIONS


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    if raw.endswith('Z'):
        raw = raw[:-1] + '+00:00'
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def make_call(message_id: str, action: str, payload: dict[str, Any]) -> list[Any]:
    return [CALL, message_id, action, payload]


def make_call_result(message_id: str, payload: dict[str, Any]) -> list[Any]:
    return [CALLRESULT, message_id, payload]


def make_call_error(
    message_id: str,
    error_code: str,
    error_description: str,
    error_details: dict[str, Any] | None = None,
) -> list[Any]:
    return [CALLERROR, message_id, error_code, error_description, error_details or {}]


def validate_incoming_frame(frame: Any) -> tuple[str | None, str | None, str | None]:
    """Return (error_code, error_description, message_id) if invalid, else (None, None, None)."""
    if not isinstance(frame, list) or len(frame) < 3:
        return 'FormationViolation', 'OCPP frame must be a JSON array with at least 3 elements.', 'invalid'
    kind = frame[0]
    message_id = frame[1]
    if not isinstance(message_id, str) or not message_id:
        return 'FormationViolation', 'OCPP messageId must be a non-empty string.', 'invalid'
    if kind == CALL:
        if len(frame) != 4:
            return 'FormationViolation', 'CALL frame must contain [2, messageId, action, payload].', message_id
        if not isinstance(frame[2], str) or not frame[2]:
            return 'FormationViolation', 'CALL action must be a non-empty string.', message_id
        if not isinstance(frame[3], dict):
            return 'FormationViolation', 'CALL payload must be a JSON object.', message_id
        return None, None, None
    if kind == CALLRESULT:
        if len(frame) != 3 or not isinstance(frame[2], dict):
            return 'FormationViolation', 'CALLRESULT frame must contain [3, messageId, payloadObject].', message_id
        return None, None, None
    if kind == CALLERROR:
        if len(frame) < 4:
            return 'FormationViolation', 'CALLERROR frame must contain [4, messageId, errorCode, description, details].', message_id
        return None, None, None
    return 'MessageTypeNotSupported', f'Unsupported OCPP message type: {kind}', message_id


def validate_remote_command(action: str, payload: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Validate and normalize CSMS -> Charge Point OCPP 1.6J command payloads."""
    if action not in ALLOWED_REMOTE_ACTIONS:
        return {}, f'Unsupported OCPP action: {action}'

    data = dict(payload or {})

    if action == 'RemoteStartTransaction':
        id_tag = str(data.get('idTag', '')).strip()
        if not id_tag:
            return {}, 'RemoteStartTransaction requires idTag.'
        if len(id_tag) > 20:
            return {}, 'OCPP 1.6J idTag must be 20 characters or fewer.'
        out: dict[str, Any] = {'idTag': id_tag}
        if 'connectorId' in data and data['connectorId'] not in (None, ''):
            try:
                connector_id = int(data['connectorId'])
            except (TypeError, ValueError):
                return {}, 'connectorId must be an integer.'
            if connector_id < 1:
                return {}, 'connectorId must be >= 1.'
            out['connectorId'] = connector_id
        if isinstance(data.get('chargingProfile'), dict):
            out['chargingProfile'] = data['chargingProfile']
        return out, None

    if action == 'RemoteStopTransaction':
        if 'transactionId' not in data or data['transactionId'] in (None, ''):
            return {}, 'RemoteStopTransaction requires transactionId.'
        try:
            tx_id = int(data['transactionId'])
        except (TypeError, ValueError):
            return {}, 'transactionId must be an integer.'
        if tx_id < 0:
            return {}, 'transactionId must be a non-negative integer.'
        return {'transactionId': tx_id}, None

    if action == 'Reset':
        reset_type = str(data.get('type', 'Soft')).strip()
        if reset_type not in VALID_RESET_TYPES:
            return {}, "Reset type must be 'Soft' or 'Hard'."
        return {'type': reset_type}, None

    if action == 'UnlockConnector':
        try:
            connector_id = int(data.get('connectorId', 0))
        except (TypeError, ValueError):
            return {}, 'UnlockConnector requires an integer connectorId.'
        if connector_id < 1:
            return {}, 'UnlockConnector connectorId must be >= 1.'
        return {'connectorId': connector_id}, None

    if action == 'ChangeAvailability':
        try:
            connector_id = int(data.get('connectorId', 0))
        except (TypeError, ValueError):
            return {}, 'ChangeAvailability requires an integer connectorId.'
        if connector_id < 0:
            return {}, 'ChangeAvailability connectorId must be >= 0 (0 = entire charger).'
        avail_type = str(data.get('type', '')).strip()
        if avail_type not in VALID_AVAILABILITY_TYPES:
            return {}, "ChangeAvailability type must be 'Operative' or 'Inoperative'."
        return {'connectorId': connector_id, 'type': avail_type}, None

    if action == 'GetConfiguration':
        keys = data.get('key')
        if keys is None or keys == '' or keys == []:
            return {}, None
        if isinstance(keys, str):
            parsed = [item.strip() for item in keys.split(',') if item.strip()]
            return ({'key': parsed} if parsed else {}), None
        if isinstance(keys, list):
            parsed = [str(item).strip() for item in keys if str(item).strip()]
            return ({'key': parsed} if parsed else {}), None
        return {}, 'GetConfiguration key must be a list of strings or comma-separated string.'

    if action == 'ChangeConfiguration':
        key = str(data.get('key', '')).strip()
        if not key:
            return {}, 'ChangeConfiguration requires key.'
        if 'value' not in data or data['value'] is None:
            return {}, 'ChangeConfiguration requires value.'
        return {'key': key, 'value': str(data['value'])}, None

    if action == 'TriggerMessage':
        requested = str(data.get('requestedMessage', '')).strip()
        if requested not in VALID_TRIGGER_MESSAGES:
            return {}, f'TriggerMessage requestedMessage must be one of: {", ".join(sorted(VALID_TRIGGER_MESSAGES))}.'
        out = {'requestedMessage': requested}
        if 'connectorId' in data and data['connectorId'] not in (None, ''):
            try:
                connector_id = int(data['connectorId'])
            except (TypeError, ValueError):
                return {}, 'TriggerMessage connectorId must be an integer.'
            if connector_id < 0:
                return {}, 'TriggerMessage connectorId must be >= 0.'
            out['connectorId'] = connector_id
        return out, None

    if action == 'GetLocalListVersion':
        return {}, None

    if action == 'SendLocalList':
        try:
            list_version = int(data.get('listVersion', 1))
        except (TypeError, ValueError):
            return {}, 'SendLocalList requires an integer listVersion.'
        update_type = str(data.get('updateType', 'Full')).strip()
        if update_type not in {'Full', 'Differential'}:
            return {}, "SendLocalList updateType must be 'Full' or 'Differential'."
        out = {'listVersion': list_version, 'updateType': update_type}
        if isinstance(data.get('localAuthorizationList'), list):
            out['localAuthorizationList'] = data['localAuthorizationList']
        return out, None

    if action == 'ReserveNow':
        try:
            connector_id = int(data.get('connectorId', 1))
            reservation_id = int(data.get('reservationId', 1))
        except (TypeError, ValueError):
            return {}, 'ReserveNow requires integer connectorId and reservationId.'
        id_tag = str(data.get('idTag', '')).strip()
        expiry = str(data.get('expiryDate', '')).strip()
        if not id_tag or not expiry:
            return {}, 'ReserveNow requires idTag and expiryDate.'
        out = {'connectorId': connector_id, 'expiryDate': expiry, 'idTag': id_tag, 'reservationId': reservation_id}
        if str(data.get('parentIdTag', '')).strip():
            out['parentIdTag'] = str(data['parentIdTag']).strip()
        return out, None

    if action == 'CancelReservation':
        try:
            reservation_id = int(data.get('reservationId', 0))
        except (TypeError, ValueError):
            return {}, 'CancelReservation requires an integer reservationId.'
        return {'reservationId': reservation_id}, None

    return data, None


@dataclass
class ParsedMeterReading:
    timestamp: str
    voltage_v: float | None = None
    current_a: float | None = None
    power_kw: float | None = None
    energy_wh: float | None = None
    soc_percent: float | None = None
    temperature_c: float | None = None
    raw: dict[str, Any] | None = None


def _to_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed:  # NaN
        return None
    return parsed


def parse_meter_values(payload: dict[str, Any]) -> list[ParsedMeterReading]:
    """Extract normalized electrical & energy measurements from an OCPP 1.6J MeterValues payload."""
    readings: list[ParsedMeterReading] = []
    entries = payload.get('meterValue') or []
    if not isinstance(entries, list):
        return readings

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ts = str(entry.get('timestamp') or utc_now_iso())
        reading = ParsedMeterReading(timestamp=ts, raw=entry)
        sampled_values = entry.get('sampledValue') or []
        if not isinstance(sampled_values, list):
            continue

        voltages: list[float] = []
        currents: list[float] = []

        for sample in sampled_values:
            if not isinstance(sample, dict):
                continue
            val = _to_float(sample.get('value'))
            if val is None:
                continue
            measurand = str(sample.get('measurand') or 'Energy.Active.Import.Register').strip()
            unit = str(sample.get('unit') or '').strip()

            if measurand == 'Voltage':
                if unit == 'kV':
                    val *= 1000.0
                voltages.append(val)
            elif measurand == 'Current.Import':
                if unit == 'mA':
                    val /= 1000.0
                currents.append(val)
            elif measurand == 'Power.Active.Import':
                if unit in ('', 'W'):
                    val /= 1000.0
                elif unit == 'MW':
                    val *= 1000.0
                reading.power_kw = round(val, 4)
            elif measurand == 'Energy.Active.Import.Register':
                if unit == 'kWh':
                    val *= 1000.0
                elif unit == 'MWh':
                    val *= 1_000_000.0
                reading.energy_wh = round(val, 3)
            elif measurand == 'SoC':
                reading.soc_percent = round(val, 2)
            elif measurand == 'Temperature':
                if unit == 'K':
                    val -= 273.15
                elif unit == 'Fahrenheit':
                    val = (val - 32.0) * 5.0 / 9.0
                reading.temperature_c = round(val, 2)

        if voltages:
            reading.voltage_v = round(sum(voltages) / len(voltages), 2)
        if currents:
            reading.current_a = round(sum(currents), 2) if len(currents) > 1 and all(
                str(s.get('phase', '')).startswith('L') for s in sampled_values if s.get('measurand') == 'Current.Import'
            ) else round(sum(currents) / len(currents), 2)
        # Keep power derived only when charger did not report Power.Active.Import directly?
        # Do NOT fabricate if neither voltage nor current exists.
        readings.append(reading)

    return readings

"""Intelligent dual-gun power allocation and OCPP 1.6J Smart Charging profile builder."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _fresh(telemetry_at: str, stale_after_seconds: int) -> bool:
    if not telemetry_at:
        return False
    try:
        value = datetime.fromisoformat(telemetry_at.replace('Z', '+00:00'))
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - value).total_seconds() <= stale_after_seconds
    except ValueError:
        return False


def build_set_charging_profile_payload(
    connector_no: int,
    allocated_kw: float,
    ocpp_transaction_id: int | None = None,
    profile_id: int = 1,
) -> dict[str, Any]:
    """Build an OCPP 1.6J SetChargingProfile CALL payload in Watts."""
    limit_watts = round(max(0.0, float(allocated_kw)) * 1000.0, 1)
    profile: dict[str, Any] = {
        'chargingProfileId': profile_id,
        'stackLevel': 0,
        'chargingProfilePurpose': 'TxProfile' if ocpp_transaction_id is not None else 'TxDefaultProfile',
        'chargingProfileKind': 'Absolute',
        'chargingSchedule': {
            'chargingRateUnit': 'W',
            'chargingSchedulePeriod': [
                {'startPeriod': 0, 'limit': limit_watts},
            ],
        },
    }
    if ocpp_transaction_id is not None:
        profile['transactionId'] = int(ocpp_transaction_id)
    return {
        'connectorId': int(connector_no),
        'csChargingProfiles': profile,
    }


def allocate_power(
    *,
    available_power_kw: float,
    site_limit_kw: float | None,
    thermal_limit_kw: float | None,
    simultaneous_supported: bool,
    guns: list[dict[str, Any]],
    charger_max_voltage_v: float | None = None,
    charger_max_current_a: float | None = None,
    stale_after_seconds: int = 15,
) -> dict[str, Any]:
    """Calculate safe per-gun active power allocations (kW).

    Considers charger hardware limit, station grid limit, thermal limit,
    simultaneous gun capability, live telemetry freshness, connector limit,
    cable limit, vehicle limit, and voltage/current envelopes.
    """
    if not simultaneous_supported and len(guns) > 1:
        return {
            'state': 'unsupported_dual_gun',
            'telemetry_source': 'configuration',
            'budget_kw': 0.0,
            'remaining_kw': 0.0,
            'allocations': [
                {
                    'connector_no': g.get('connector_no'),
                    'allocated_kw': 0.0,
                    'requested_kw': max(0.0, float(g.get('requested_kw') or 0)),
                    'safety_state': 'blocked_unsupported_hardware',
                    'telemetry_source': g.get('telemetry_source', 'configuration'),
                }
                for g in guns
            ],
        }

    limits = [float(x) for x in (available_power_kw, site_limit_kw, thermal_limit_kw) if x is not None]
    budget = max(0.0, min(limits)) if limits else 0.0
    initial_budget = budget

    eligible: list[dict[str, Any]] = []
    result: list[dict[str, Any]] = []

    for gun in guns:
        connector = gun.get('connector_no')
        requested = max(0.0, float(gun.get('requested_kw') or 0))
        telemetry_source = str(gun.get('telemetry_source') or 'real')
        valid = _fresh(str(gun.get('telemetry_at') or ''), stale_after_seconds)
        if not valid:
            result.append({
                'connector_no': connector,
                'allocated_kw': 0.0,
                'requested_kw': requested,
                'safety_state': 'blocked_stale_telemetry',
                'telemetry_source': telemetry_source if telemetry_source != 'real' else 'stale',
            })
            continue

        # Voltage safety check
        voltage_v = float(gun['voltage_v']) if gun.get('voltage_v') is not None else None
        if charger_max_voltage_v is not None and voltage_v is not None and voltage_v > charger_max_voltage_v:
            result.append({
                'connector_no': connector,
                'allocated_kw': 0.0,
                'requested_kw': requested,
                'safety_state': 'blocked_overvoltage',
                'telemetry_source': telemetry_source,
            })
            continue

        caps: list[float] = [requested]
        for key in ('max_power_kw', 'vehicle_limit_kw', 'cable_limit_kw'):
            if gun.get(key) is not None:
                caps.append(max(0.0, float(gun[key])))

        # Compute electrical power cap from voltage * min(current limits) if provided
        current_caps: list[float] = []
        for c_key in ('vehicle_max_current_a', 'cable_max_current_a', 'connector_max_current_a'):
            if gun.get(c_key) is not None:
                current_caps.append(max(0.0, float(gun[c_key])))
        if charger_max_current_a is not None:
            current_caps.append(max(0.0, float(charger_max_current_a)))
        if voltage_v is not None and voltage_v > 0 and current_caps:
            electrical_kw = (voltage_v * min(current_caps)) / 1000.0
            caps.append(max(0.0, electrical_kw))

        eligible.append({
            'gun': gun,
            'cap': min(caps),
            'priority': float(gun.get('priority') or 0),
        })

    # Allocate in priority order (deterministic tie-break by connector_no)
    eligible.sort(key=lambda x: (-x['priority'], str(x['gun'].get('connector_no'))))
    for item in eligible:
        allocation = min(item['cap'], budget)
        budget = max(0.0, budget - allocation)
        g = item['gun']
        result.append({
            'connector_no': g.get('connector_no'),
            'allocated_kw': round(allocation, 3),
            'requested_kw': round(item['cap'], 3),
            'safety_state': 'safe' if allocation > 0 or item['cap'] == 0 else 'throttled_budget_exhausted',
            'telemetry_source': str(g.get('telemetry_source') or 'real'),
        })

    result.sort(key=lambda x: int(x.get('connector_no') or 0))
    return {
        'state': 'allocated',
        'telemetry_source': 'real',
        'budget_kw': round(initial_budget, 3),
        'remaining_kw': round(budget, 3),
        'allocations': result,
    }

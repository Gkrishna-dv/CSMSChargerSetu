"""EV compatibility checking, versioning, and authorized source helpers."""
from __future__ import annotations

import json
from typing import Any

from ..models import Charger, ChargerCapability, Connector, EvVehicle


def vehicle_to_dict(x: EvVehicle) -> dict[str, Any]:
    return {
        'id': x.id,
        'manufacturer': x.manufacturer,
        'model': x.model,
        'variant': x.variant,
        'battery_variant': x.battery_variant,
        'connector_type': x.connector_type,
        'current_type': x.current_type,
        'max_ac_power_kw': x.max_ac_power_kw,
        'max_dc_power_kw': x.max_dc_power_kw,
        'max_charge_power_kw': x.max_charge_power_kw,
        'battery_capacity_kwh': x.battery_capacity_kwh,
        'min_voltage_v': x.min_voltage_v,
        'max_voltage_v': x.max_voltage_v,
        'max_current_a': x.max_current_a,
        'version': x.version,
        'verified_at': x.verified_at,
        'source_status': x.source_status,
        'approval_note': x.approval_note,
        'created_at': x.created_at,
        'updated_at': x.updated_at,
    }


def check_vehicle_charger_compatibility(
    vehicle: EvVehicle,
    charger: Charger,
    connector: Connector | None,
    capability: ChargerCapability | None,
) -> dict[str, Any]:
    """Compare EV charging specs against charger/connector/capability hardware limits."""
    reasons: list[str] = []
    warnings: list[str] = []

    if vehicle.source_status != 'approved':
        warnings.append(f'Vehicle specification status is {vehicle.source_status!r} (not yet approved).')

    conn_type = (connector.connector_type if connector else '') or ''
    curr_type = (connector.current_type if connector else charger.power_type) or ''

    # Connector type check
    if vehicle.connector_type and conn_type:
        v_types = {t.strip().lower() for t in vehicle.connector_type.replace('/', ',').split(',') if t.strip()}
        if conn_type.strip().lower() not in v_types:
            reasons.append(f'Connector mismatch: vehicle uses {vehicle.connector_type}, connector has {conn_type}.')

    # Current type (AC/DC) check
    if vehicle.current_type and curr_type:
        v_curr = {t.strip().upper() for t in vehicle.current_type.replace('/', ',').split(',') if t.strip()}
        if curr_type.strip().upper() not in v_curr:
            reasons.append(f'Current type mismatch: vehicle supports {vehicle.current_type}, connector provides {curr_type}.')

    # Voltage envelope check (DC fast charging)
    charger_max_v = capability.max_voltage_v if capability else None
    if charger_max_v is not None and vehicle.min_voltage_v is not None:
        if vehicle.min_voltage_v > charger_max_v:
            reasons.append(
                f'Voltage mismatch: vehicle minimum {vehicle.min_voltage_v} V exceeds charger max {charger_max_v} V.'
            )
    if charger_max_v is not None and vehicle.max_voltage_v is not None and vehicle.max_voltage_v > charger_max_v:
        warnings.append(
            f'Charger max voltage ({charger_max_v} V) is below vehicle max ({vehicle.max_voltage_v} V); charging may derate.'
        )

    # Effective achievable power calculation
    charger_kw = float((connector.max_power_kw if connector else charger.power_kw) or charger.power_kw or 0)
    if capability and capability.cabinet_max_power_kw:
        charger_kw = min(charger_kw, float(capability.cabinet_max_power_kw))

    if curr_type.strip().upper() == 'AC':
        ev_kw = vehicle.max_ac_power_kw or vehicle.max_charge_power_kw
    else:
        ev_kw = vehicle.max_dc_power_kw or vehicle.max_charge_power_kw

    effective_kw = round(min(charger_kw, float(ev_kw)), 2) if ev_kw else round(charger_kw, 2)

    if capability and capability.max_current_a and vehicle.max_current_a and vehicle.max_current_a < capability.max_current_a:
        warnings.append(
            f'Vehicle max current ({vehicle.max_current_a} A) will cap current below charger limit ({capability.max_current_a} A).'
        )

    return {
        'compatible': len(reasons) == 0,
        'effective_max_power_kw': effective_kw if len(reasons) == 0 else 0.0,
        'charger_power_kw': charger_kw,
        'vehicle_power_kw': ev_kw,
        'reasons': reasons,
        'warnings': warnings,
        'vehicle': vehicle_to_dict(vehicle),
        'charger_id': charger.charger_id,
        'connector_no': connector.connector_no if connector else None,
    }


def snapshot_vehicle_json(vehicle: EvVehicle) -> str:
    return json.dumps(vehicle_to_dict(vehicle), sort_keys=True)

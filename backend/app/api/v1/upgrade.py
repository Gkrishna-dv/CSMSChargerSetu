import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_admin, require_permission
from ...models import (
    Charger,
    ChargerCapability,
    ChargingSession,
    Connector,
    EvDataSyncSource,
    EvDiscoveryRecord,
    EvSpecificationSource,
    EvVehicle,
    EvVehicleVersion,
    FirmwareFile,
    FirmwareJob,
    FirmwareStatusEvent,
    PowerAllocation,
    Station,
    StatusIncident,
)
from ...models.auth import UserAccount
from ...ocpp.manager import manager
from ...schemas.upgrade import (
    AllocationRequest,
    ChargerCapabilityUpdate,
    DiscoveryCreate,
    EvCompatibilityCheckRequest,
    EvReviewPayload,
    EvSyncSourceCreate,
    EvSyncSubmitRequest,
    EvVehicleCreate,
    EvVehicleUpdate,
    FirmwareApproval,
    FirmwareJobCreate,
    ReviewPayload,
)
from ...services.ev_service import check_vehicle_charger_compatibility, snapshot_vehicle_json, vehicle_to_dict
from ...services.firmware_service import (
    build_firmware_download_url,
    generate_download_token,
    save_firmware_file,
    validate_firmware_bytes,
    verify_stored_firmware_integrity,
)
from ...services.power_sharing import allocate_power, build_set_charging_profile_payload

router = APIRouter(prefix='/upgrade', tags=['EV compatibility, firmware and power sharing'])
public_upgrade_router = APIRouter(prefix='/upgrade', tags=['firmware download'])


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


# ── EV Compatibility Database ────────────────────────────────────────────────


@router.get('/ev-compatibility')
async def list_ev_compatibility(
    status: str | None = None,
    manufacturer: str | None = None,
    search: str | None = None,
    connector_type: str | None = None,
    current_type: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'sessions.read')),
):
    query = select(EvVehicle).order_by(EvVehicle.manufacturer, EvVehicle.model, EvVehicle.variant)
    if status:
        query = query.where(EvVehicle.source_status == status)
    if manufacturer:
        query = query.where(EvVehicle.manufacturer.ilike(f'%{manufacturer.strip()}%'))
    if connector_type:
        query = query.where(EvVehicle.connector_type.ilike(f'%{connector_type.strip()}%'))
    if current_type:
        query = query.where(EvVehicle.current_type.ilike(f'%{current_type.strip()}%'))
    if search:
        like = f'%{search.strip()}%'
        query = query.where(
            (EvVehicle.manufacturer.ilike(like))
            | (EvVehicle.model.ilike(like))
            | (EvVehicle.variant.ilike(like))
            | (EvVehicle.battery_variant.ilike(like))
        )
    rows = (await db.scalars(query)).all()
    return [vehicle_to_dict(x) for x in rows]


@router.post('/ev-compatibility', status_code=201)
async def create_ev_compatibility(
    payload: EvVehicleCreate,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('chargers.manage', 'settings.manage')),
):
    duplicate = await db.scalar(
        select(EvVehicle).where(
            EvVehicle.manufacturer == payload.manufacturer.strip(),
            EvVehicle.model == payload.model.strip(),
            EvVehicle.variant == payload.variant.strip(),
            EvVehicle.battery_variant == payload.battery_variant.strip(),
        )
    )
    if duplicate:
        raise HTTPException(409, 'This exact EV battery variant already exists')
    stamp = now()
    data = payload.model_dump(exclude={'source_url', 'source_name', 'source_version', 'is_authorized'})
    data['manufacturer'] = payload.manufacturer.strip()
    data['model'] = payload.model.strip()
    data['variant'] = payload.variant.strip()
    data['battery_variant'] = payload.battery_variant.strip()
    approved_direct = bool(payload.is_authorized and user.role == 'admin')
    row = EvVehicle(
        **data,
        version=1,
        source_status='approved' if approved_direct else 'pending',
        created_at=stamp,
        updated_at=stamp,
    )
    db.add(row)
    await db.flush()
    if payload.source_url:
        db.add(
            EvSpecificationSource(
                vehicle_id=row.id,
                source_url=payload.source_url,
                source_name=payload.source_name,
                source_version=payload.source_version,
                retrieved_at=stamp,
                is_authorized=payload.is_authorized,
            )
        )
    db.add(
        EvVehicleVersion(
            vehicle_id=row.id,
            version=1,
            snapshot_json=snapshot_vehicle_json(row),
            changed_by=user.username,
            change_note='Initial registration',
            created_at=stamp,
        )
    )
    await db.commit()
    return vehicle_to_dict(row)


@router.put('/ev-compatibility/{vehicle_id}')
async def update_ev_compatibility(
    vehicle_id: int,
    payload: EvVehicleUpdate,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('chargers.manage', 'settings.manage')),
):
    row = await db.get(EvVehicle, vehicle_id)
    if not row:
        raise HTTPException(404, 'EV vehicle not found')
    updates = payload.model_dump(exclude_unset=True, exclude={'change_note'})
    for k, v in updates.items():
        setattr(row, k, v)
    row.version = int(row.version or 1) + 1
    row.updated_at = now()
    db.add(
        EvVehicleVersion(
            vehicle_id=row.id,
            version=row.version,
            snapshot_json=snapshot_vehicle_json(row),
            changed_by=user.username,
            change_note=payload.change_note or 'Specification updated',
            created_at=row.updated_at,
        )
    )
    await db.commit()
    return vehicle_to_dict(row)


@router.post('/ev-compatibility/{vehicle_id}/review')
async def review_ev_compatibility(
    vehicle_id: int,
    payload: EvReviewPayload,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_admin),
):
    row = await db.get(EvVehicle, vehicle_id)
    if not row:
        raise HTTPException(404, 'EV vehicle not found')
    stamp = now()
    row.source_status = 'approved' if payload.decision == 'approve' else 'rejected'
    row.approval_note = payload.note
    if payload.decision == 'approve' and not row.verified_at:
        row.verified_at = stamp
    row.version = int(row.version or 1) + 1
    row.updated_at = stamp
    db.add(
        EvVehicleVersion(
            vehicle_id=row.id,
            version=row.version,
            snapshot_json=snapshot_vehicle_json(row),
            changed_by=user.username,
            change_note=f'Review: {payload.decision} ({payload.note})'.strip(),
            created_at=stamp,
        )
    )
    await db.commit()
    return vehicle_to_dict(row)


@router.get('/ev-compatibility/{vehicle_id}/versions')
async def ev_version_history(
    vehicle_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'sessions.read')),
):
    row = await db.get(EvVehicle, vehicle_id)
    if not row:
        raise HTTPException(404, 'EV vehicle not found')
    versions = (
        await db.scalars(
            select(EvVehicleVersion).where(EvVehicleVersion.vehicle_id == vehicle_id).order_by(EvVehicleVersion.version.desc())
        )
    ).all()
    sources = (
        await db.scalars(
            select(EvSpecificationSource).where(EvSpecificationSource.vehicle_id == vehicle_id).order_by(EvSpecificationSource.id.desc())
        )
    ).all()
    return {
        'vehicle': vehicle_to_dict(row),
        'versions': [
            {
                'id': v.id,
                'version': v.version,
                'snapshot': json.loads(v.snapshot_json or '{}'),
                'changed_by': v.changed_by,
                'change_note': v.change_note,
                'created_at': v.created_at,
            }
            for v in versions
        ],
        'sources': [
            {
                'id': s.id,
                'source_url': s.source_url,
                'source_name': s.source_name,
                'source_version': s.source_version,
                'retrieved_at': s.retrieved_at,
                'is_authorized': s.is_authorized,
            }
            for s in sources
        ],
    }


@router.post('/ev-compatibility/check')
async def check_ev_compatibility(
    payload: EvCompatibilityCheckRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'sessions.read')),
):
    vehicle = await db.get(EvVehicle, payload.vehicle_id)
    if not vehicle:
        raise HTTPException(404, 'EV vehicle not found')
    charger = await db.scalar(select(Charger).where(Charger.charger_id == payload.charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    capability = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == charger.charger_id))
    if payload.connector_no is not None:
        connector = await db.scalar(
            select(Connector).where(Connector.charger_id == charger.charger_id, Connector.connector_no == payload.connector_no)
        )
        if not connector:
            raise HTTPException(404, f'Connector {payload.connector_no} not found on {charger.charger_id}')
    else:
        connector = await db.scalar(
            select(Connector).where(Connector.charger_id == charger.charger_id).order_by(Connector.connector_no).limit(1)
        )
    return check_vehicle_charger_compatibility(vehicle, charger, connector, capability)


# ── Authorized Data-Source Synchronization & Discovery Queue ───────────────────


@router.get('/ev-sources')
async def list_sync_sources(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'settings.manage')),
):
    rows = (await db.scalars(select(EvDataSyncSource).order_by(EvDataSyncSource.id.desc()))).all()
    return [
        {
            'id': s.id,
            'name': s.name,
            'base_url': s.base_url,
            'is_authorized': s.is_authorized,
            'last_synced_at': s.last_synced_at,
            'last_sync_status': s.last_sync_status,
            'created_at': s.created_at,
        }
        for s in rows
    ]


@router.post('/ev-sources', status_code=201)
async def register_sync_source(
    payload: EvSyncSourceCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    if await db.scalar(select(EvDataSyncSource).where(EvDataSyncSource.name == payload.name.strip())):
        raise HTTPException(409, 'Sync source already exists')
    row = EvDataSyncSource(
        name=payload.name.strip(),
        base_url=payload.base_url.strip(),
        is_authorized=payload.is_authorized,
        created_at=now(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {'id': row.id, 'name': row.name, 'is_authorized': row.is_authorized}


@router.post('/ev-sources/sync', status_code=201)
async def sync_from_authorized_source(
    payload: EvSyncSubmitRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    source = await db.get(EvDataSyncSource, payload.source_id)
    if not source:
        raise HTTPException(404, 'Sync source not found')
    if not source.is_authorized:
        raise HTTPException(403, 'Sync rejected: data source is not authorized.')

    stamp = now()
    created_ids: list[int] = []
    conflicts = 0
    for item in payload.records:
        mfr = str(item.get('manufacturer', '')).strip()
        mdl = str(item.get('model', '')).strip()
        var = str(item.get('variant', '')).strip()
        bat = str(item.get('battery_variant', '')).strip()
        conflict = await db.scalar(
            select(EvVehicle).where(
                EvVehicle.manufacturer == mfr,
                EvVehicle.model == mdl,
                EvVehicle.variant == var,
                EvVehicle.battery_variant == bat,
            )
        )
        if conflict:
            conflicts += 1
        rec = EvDiscoveryRecord(
            vehicle_id=conflict.id if conflict else None,
            payload_json=json.dumps(item),
            source_url=source.base_url,
            source_version=payload.source_version,
            state='conflict' if conflict else 'pending',
            conflict_reason='Matching variant already exists' if conflict else '',
            created_at=stamp,
        )
        db.add(rec)
        await db.flush()
        created_ids.append(rec.id)
    source.last_synced_at = stamp
    source.last_sync_status = f'synced_{len(created_ids)}'
    await db.commit()
    return {'source': source.name, 'records_staged': len(created_ids), 'conflicts': conflicts, 'record_ids': created_ids}


@router.post('/discovery', status_code=201)
async def create_discovery(
    payload: DiscoveryCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'settings.manage')),
):
    conflict = await db.scalar(
        select(EvVehicle).where(
            EvVehicle.manufacturer == payload.manufacturer,
            EvVehicle.model == payload.model,
            EvVehicle.variant == payload.variant,
            EvVehicle.battery_variant == payload.battery_variant,
        )
    )
    record = EvDiscoveryRecord(
        vehicle_id=conflict.id if conflict else None,
        payload_json=json.dumps(payload.payload),
        source_url=payload.source_url,
        source_version=payload.source_version,
        state='conflict' if conflict else 'pending',
        conflict_reason='Matching variant already exists' if conflict else '',
        created_at=now(),
    )
    db.add(record)
    await db.commit()
    return {'id': record.id, 'state': record.state, 'duplicate_vehicle_id': conflict.id if conflict else None}


@router.get('/discovery')
async def list_discovery(
    state: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'settings.manage')),
):
    query = select(EvDiscoveryRecord).order_by(EvDiscoveryRecord.id.desc())
    if state:
        query = query.where(EvDiscoveryRecord.state == state)
    rows = (await db.scalars(query)).all()
    return [
        {
            'id': x.id,
            'vehicle_id': x.vehicle_id,
            'payload': json.loads(x.payload_json or '{}'),
            'source_url': x.source_url,
            'source_version': x.source_version,
            'state': x.state,
            'conflict_reason': x.conflict_reason,
            'created_at': x.created_at,
        }
        for x in rows
    ]


@router.post('/discovery/{record_id}/review')
async def review_discovery(
    record_id: int,
    payload: ReviewPayload,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_admin),
):
    row = await db.get(EvDiscoveryRecord, record_id)
    if not row:
        raise HTTPException(404, 'Discovery record not found')
    stamp = now()
    if payload.decision == 'approve':
        data = json.loads(row.payload_json or '{}')
        if not (data.get('manufacturer') and data.get('model')):
            raise HTTPException(422, 'Approval requires manufacturer and model in the discovery payload')
        vehicle = await db.get(EvVehicle, row.vehicle_id) if row.vehicle_id else None
        if not vehicle:
            vehicle = EvVehicle(
                manufacturer=data['manufacturer'],
                model=data['model'],
                variant=data.get('variant', ''),
                battery_variant=data.get('battery_variant', ''),
                connector_type=data.get('connector_type', ''),
                current_type=data.get('current_type', ''),
                max_ac_power_kw=data.get('max_ac_power_kw'),
                max_dc_power_kw=data.get('max_dc_power_kw'),
                max_charge_power_kw=data.get('max_charge_power_kw'),
                battery_capacity_kwh=data.get('battery_capacity_kwh'),
                min_voltage_v=data.get('min_voltage_v'),
                max_voltage_v=data.get('max_voltage_v'),
                max_current_a=data.get('max_current_a'),
                verified_at=data.get('verified_at') or stamp,
                source_status='approved',
                version=1,
                created_at=stamp,
                updated_at=stamp,
            )
            db.add(vehicle)
            await db.flush()
            row.vehicle_id = vehicle.id
        else:
            for field in ('connector_type', 'current_type', 'max_ac_power_kw', 'max_dc_power_kw', 'max_charge_power_kw', 'battery_capacity_kwh', 'min_voltage_v', 'max_voltage_v', 'max_current_a'):
                if data.get(field) is not None:
                    setattr(vehicle, field, data[field])
            vehicle.version = int(vehicle.version or 1) + 1
            vehicle.verified_at = data.get('verified_at') or stamp
            vehicle.source_status = 'approved'
            vehicle.approval_note = payload.note
            vehicle.updated_at = stamp
        db.add(
            EvSpecificationSource(
                vehicle_id=vehicle.id,
                source_url=row.source_url,
                source_version=row.source_version,
                retrieved_at=stamp,
                is_authorized=True,
                raw_excerpt=json.dumps(data),
            )
        )
        db.add(
            EvVehicleVersion(
                vehicle_id=vehicle.id,
                version=vehicle.version,
                snapshot_json=snapshot_vehicle_json(vehicle),
                changed_by=user.username,
                change_note=f'Discovery #{row.id} approved',
                created_at=stamp,
            )
        )
        row.state = 'approved'
    else:
        row.state = 'rejected'
    row.reviewed_by = user.username
    row.reviewed_at = stamp
    row.conflict_reason = payload.note
    await db.commit()
    return {'id': row.id, 'state': row.state, 'vehicle_id': row.vehicle_id}


# ── Hardware Capabilities ────────────────────────────────────────────────────


def _cap_dict(c: ChargerCapability) -> dict:
    return {
        'id': c.id,
        'charger_id': c.charger_id,
        'ocpp_version': c.ocpp_version,
        'hardware_version': c.hardware_version,
        'connector_count': c.connector_count,
        'simultaneous_guns_supported': c.simultaneous_guns_supported,
        'smart_charging_supported': c.smart_charging_supported,
        'firmware_update_supported': c.firmware_update_supported,
        'supported_actions': json.loads(c.supported_actions_json or '[]'),
        'cabinet_max_power_kw': c.cabinet_max_power_kw,
        'max_voltage_v': c.max_voltage_v,
        'max_current_a': c.max_current_a,
        'thermal_limit_kw': c.thermal_limit_kw,
        'verified_source': c.verified_source,
        'configured_by': c.configured_by,
        'updated_at': c.updated_at,
    }


@router.get('/capabilities')
async def list_capabilities(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'analytics.read')),
):
    rows = (await db.scalars(select(ChargerCapability).order_by(ChargerCapability.charger_id))).all()
    return [_cap_dict(x) for x in rows]


@router.get('/chargers/{charger_id}/capability')
async def get_capability(
    charger_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'analytics.read')),
):
    row = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == charger_id))
    if not row:
        raise HTTPException(404, 'Charger capability profile not configured')
    return _cap_dict(row)


@router.put('/chargers/{charger_id}/capability')
async def update_capability(
    charger_id: str,
    payload: ChargerCapabilityUpdate,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('chargers.manage')),
):
    if not await db.scalar(select(Charger).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    row = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == charger_id))
    if not row:
        row = ChargerCapability(charger_id=charger_id)
        db.add(row)
    row.ocpp_version = payload.ocpp_version
    row.hardware_version = payload.hardware_version
    row.connector_count = payload.connector_count
    row.simultaneous_guns_supported = payload.simultaneous_guns_supported
    row.smart_charging_supported = payload.smart_charging_supported
    row.firmware_update_supported = payload.firmware_update_supported
    row.supported_actions_json = json.dumps(payload.supported_actions)
    row.cabinet_max_power_kw = payload.cabinet_max_power_kw
    row.max_voltage_v = payload.max_voltage_v
    row.max_current_a = payload.max_current_a
    row.thermal_limit_kw = payload.thermal_limit_kw
    row.verified_source = payload.verified_source
    row.configured_by = user.username
    row.updated_at = now()
    await db.commit()
    await db.refresh(row)
    return _cap_dict(row)


# ── Intelligent Dual-Gun Power Allocation ────────────────────────────────────


@router.post('/power-allocation/calculate')
async def calculate_power(
    payload: AllocationRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('chargers.manage', 'ocpp.operate')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == payload.charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    capability = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == payload.charger_id))
    if not capability:
        raise HTTPException(409, 'Charger capability must be configured before power allocation')

    station = await db.get(Station, charger.station_id)
    effective_available = min(
        [x for x in (payload.available_power_kw, capability.cabinet_max_power_kw) if x is not None]
    )
    effective_site = payload.site_limit_kw if payload.site_limit_kw is not None else (station.grid_limit_kw if station else None)
    effective_thermal = payload.thermal_limit_kw if payload.thermal_limit_kw is not None else capability.thermal_limit_kw

    result = allocate_power(
        available_power_kw=effective_available,
        site_limit_kw=effective_site,
        thermal_limit_kw=effective_thermal,
        simultaneous_supported=capability.simultaneous_guns_supported,
        guns=payload.guns,
        charger_max_voltage_v=capability.max_voltage_v,
        charger_max_current_a=capability.max_current_a,
        stale_after_seconds=payload.stale_after_seconds,
    )

    # Apply OCPP 1.6 Smart Charging profiles when hardware supports it and charger is connected.
    for item in result['allocations']:
        connector_no = int(item.get('connector_no') or 0)
        gun = next((g for g in payload.guns if int(g.get('connector_no') or 0) == connector_no), {})
        profile_applied = False
        profile_status = 'not_requested'
        profile_resp: dict = {}

        if item['safety_state'] == 'safe' and payload.apply_ocpp_profiles:
            if not capability.smart_charging_supported:
                profile_status = 'unsupported_by_hardware'
            elif payload.charger_id not in manager.chargers:
                profile_status = 'charger_not_connected'
            else:
                tx_id = gun.get('ocpp_transaction_id')
                ocpp_payload = build_set_charging_profile_payload(
                    connector_no=connector_no,
                    allocated_kw=float(item['allocated_kw']),
                    ocpp_transaction_id=int(tx_id) if tx_id is not None else None,
                    profile_id=max(1, connector_no),
                )
                cmd_res = await manager.send_command(
                    payload.charger_id,
                    'SetChargingProfile',
                    ocpp_payload,
                    initiated_by=user.username,
                )
                profile_resp = cmd_res
                profile_status = str(cmd_res.get('status', 'Unknown'))
                profile_applied = bool(cmd_res.get('confirmed') and profile_status == 'Accepted')

        item['profile_applied'] = profile_applied
        item['profile_status'] = profile_status

        db.add(
            PowerAllocation(
                charger_id=payload.charger_id,
                connector_no=connector_no,
                session_id=str(gun.get('session_id') or ''),
                requested_kw=float(item.get('requested_kw') or 0),
                allocated_kw=float(item.get('allocated_kw') or 0),
                voltage_v=gun.get('voltage_v'),
                current_a=gun.get('current_a'),
                measured_power_kw=gun.get('measured_power_kw'),
                telemetry_at=str(gun.get('telemetry_at') or ''),
                telemetry_source=str(item.get('telemetry_source') or 'unknown'),
                safety_state=item['safety_state'],
                profile_applied=profile_applied,
                profile_status=profile_status,
                profile_response_json=json.dumps(profile_resp, default=str),
                created_at=now(),
            )
        )
    await db.commit()
    return result


@router.get('/chargers/{charger_id}/power-allocation')
async def allocation_history(
    charger_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'analytics.read')),
):
    rows = (
        await db.scalars(
            select(PowerAllocation)
            .where(PowerAllocation.charger_id == charger_id)
            .order_by(PowerAllocation.id.desc())
            .limit(100)
        )
    ).all()
    return [
        {
            'id': x.id,
            'charger_id': x.charger_id,
            'connector_no': x.connector_no,
            'session_id': x.session_id,
            'requested_kw': x.requested_kw,
            'allocated_kw': x.allocated_kw,
            'voltage_v': x.voltage_v,
            'current_a': x.current_a,
            'measured_power_kw': x.measured_power_kw,
            'telemetry_at': x.telemetry_at,
            'telemetry_source': x.telemetry_source,
            'safety_state': x.safety_state,
            'profile_applied': x.profile_applied,
            'profile_status': x.profile_status,
            'created_at': x.created_at,
        }
        for x in rows
    ]


# ── Firmware Management & Secure Download ────────────────────────────────────


@router.get('/firmware-files')
async def list_firmware_files(
    charger_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate')),
):
    q = select(FirmwareFile).order_by(FirmwareFile.id.desc())
    if charger_id:
        q = q.where(FirmwareFile.charger_id == charger_id)
    rows = (await db.scalars(q)).all()
    return [
        {
            'id': f.id,
            'charger_id': f.charger_id,
            'filename': f.filename,
            'manufacturer': f.manufacturer,
            'charger_model': f.charger_model,
            'hardware_version': f.hardware_version,
            'firmware_version': f.firmware_version,
            'sha256_checksum': f.sha256_checksum,
            'file_size_bytes': f.file_size_bytes,
            'source_url': f.source_url,
            'is_authorized': f.is_authorized,
            'notes': f.notes,
            'status': f.status,
            'uploaded_at': f.uploaded_at,
        }
        for f in rows
    ]


@router.post('/chargers/{charger_id}/firmware-files', status_code=201)
async def upload_validated_firmware(
    charger_id: str,
    file: UploadFile = File(...),
    manufacturer: str = Form(''),
    charger_model: str = Form(''),
    hardware_version: str = Form(''),
    firmware_version: str = Form(''),
    expected_sha256: str = Form(''),
    source_url: str = Form(''),
    is_authorized: bool = Form(False),
    notes: str = Form(''),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    content = await file.read()
    digest, size_bytes, err = validate_firmware_bytes(file.filename or '', content, expected_sha256=expected_sha256)
    if err:
        raise HTTPException(422, err)

    target = save_firmware_file(charger_id, file.filename or 'firmware.bin', content, digest)
    row = FirmwareFile(
        charger_id=charger_id,
        filename=file.filename or 'firmware.bin',
        storage_path=str(target),
        manufacturer=manufacturer.strip() or charger.manufacturer,
        charger_model=charger_model.strip() or charger.model,
        hardware_version=hardware_version.strip(),
        firmware_version=firmware_version.strip(),
        sha256_checksum=digest,
        file_size_bytes=size_bytes,
        source_url=source_url.strip(),
        is_authorized=is_authorized,
        notes=notes.strip(),
        status='Verified' if is_authorized else 'Uploaded · unverified source',
        uploaded_at=now(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        'id': row.id,
        'charger_id': row.charger_id,
        'filename': row.filename,
        'sha256_checksum': row.sha256_checksum,
        'file_size_bytes': row.file_size_bytes,
        'is_authorized': row.is_authorized,
        'status': row.status,
    }


@router.post('/chargers/{charger_id}/firmware-jobs', status_code=201)
async def create_firmware_job(
    charger_id: str,
    payload: FirmwareJobCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate')),
):
    if not await db.scalar(select(Charger).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    fw = await db.get(FirmwareFile, payload.firmware_file_id)
    if not fw:
        raise HTTPException(404, 'Firmware file not found')
    if not fw.is_authorized:
        raise HTTPException(403, 'Firmware package is not from an authorized source.')
    if not verify_stored_firmware_integrity(fw.storage_path, fw.sha256_checksum):
        raise HTTPException(422, 'Stored firmware file failed SHA-256 integrity verification.')

    capability = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == charger_id))
    if not capability or not capability.firmware_update_supported:
        raise HTTPException(409, 'Charger capability profile does not support firmware updates.')

    active = await db.scalar(
        select(ChargingSession).where(
            ChargingSession.charger_id == charger_id,
            ChargingSession.status.in_(['Charging', 'Active', 'Starting', 'Stopping']),
        )
    )
    if active:
        raise HTTPException(409, 'Firmware update cannot be scheduled during an active charging session')

    job = FirmwareJob(
        charger_id=charger_id,
        firmware_file_id=payload.firmware_file_id,
        scheduled_at=payload.scheduled_at,
        state='pending_approval',
        requested_at=now(),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return {'id': job.id, 'state': job.state}


@router.post('/firmware-jobs/{job_id}/approve')
async def approve_firmware_job(
    job_id: int,
    payload: FirmwareApproval,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_admin),
):
    job = await db.get(FirmwareJob, job_id)
    if not job:
        raise HTTPException(404, 'Firmware job not found')
    if not payload.approved:
        job.state = 'rejected'
        job.error_detail = payload.note
        await db.commit()
        return {'id': job.id, 'state': job.state}

    capability = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == job.charger_id))
    supported_actions = json.loads(capability.supported_actions_json or '[]') if capability else []
    if not capability or not capability.firmware_update_supported or (supported_actions and 'UpdateFirmware' not in supported_actions):
        raise HTTPException(409, 'Charger capability does not confirm UpdateFirmware support')

    active = await db.scalar(
        select(ChargingSession).where(
            ChargingSession.charger_id == job.charger_id,
            ChargingSession.status.in_(['Charging', 'Active', 'Starting', 'Stopping']),
        )
    )
    if active:
        raise HTTPException(409, 'Firmware update cannot start during an active charging session')

    firmware = await db.get(FirmwareFile, job.firmware_file_id)
    if not firmware or not firmware.is_authorized:
        raise HTTPException(403, 'Firmware file is not authorized for deployment.')
    if not verify_stored_firmware_integrity(firmware.storage_path, firmware.sha256_checksum):
        raise HTTPException(422, 'Firmware file failed integrity check before dispatch.')

    token = generate_download_token()
    base_url = payload.base_download_url or str(request.base_url).rstrip('/')
    download_url = build_firmware_download_url(firmware.id, token, base_url=base_url)

    job.state = 'dispatching'
    job.approved_by = user.username
    job.started_at = now()
    job.last_status = 'Requested'
    job.download_token = token
    job.download_url = download_url
    await db.commit()

    retrieve_date = job.scheduled_at or now()
    result = await manager.send_command(
        job.charger_id,
        'UpdateFirmware',
        {'location': download_url, 'retrieveDate': retrieve_date},
        initiated_by=user.username,
    )
    confirmed = bool(result.get('confirmed'))
    job.last_status = str(result.get('status', 'Unknown'))
    # Never claim firmware update succeeded on UpdateFirmware.conf alone;
    # 'sent' only means charger accepted the download request. Completion requires FirmwareStatusNotification('Installed').
    if confirmed and job.last_status in {'Accepted', 'OK'}:
        job.state = 'sent'
    else:
        job.state = 'failed'
        job.error_detail = str(result.get('detail', result.get('description', 'UpdateFirmware not confirmed by charger')))
    await db.commit()
    return {'id': job.id, 'state': job.state, 'download_url': download_url, 'ocpp_result': result}


@router.get('/firmware-jobs')
async def list_firmware_jobs(
    charger_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate')),
):
    q = select(FirmwareJob).order_by(FirmwareJob.id.desc())
    if charger_id:
        q = q.where(FirmwareJob.charger_id == charger_id)
    rows = (await db.scalars(q)).all()
    out = []
    for x in rows:
        events = (
            await db.scalars(
                select(FirmwareStatusEvent).where(FirmwareStatusEvent.job_id == x.id).order_by(FirmwareStatusEvent.id.desc())
            )
        ).all()
        out.append({
            'id': x.id,
            'charger_id': x.charger_id,
            'firmware_file_id': x.firmware_file_id,
            'state': x.state,
            'last_status': x.last_status,
            'download_url': x.download_url,
            'approved_by': x.approved_by,
            'error_detail': x.error_detail,
            'requested_at': x.requested_at,
            'started_at': x.started_at,
            'completed_at': x.completed_at,
            'events': [{'status': e.status, 'received_at': e.received_at} for e in events],
        })
    return out


@public_upgrade_router.get('/firmware-files/{firmware_id}/download')
async def download_firmware_binary(
    firmware_id: int,
    token: str = Query(..., min_length=8),
    db: AsyncSession = Depends(get_db),
):
    job = await db.scalar(
        select(FirmwareJob).where(
            FirmwareJob.firmware_file_id == firmware_id,
            FirmwareJob.download_token == token,
            FirmwareJob.state.in_(['dispatching', 'sent', 'downloading', 'installing']),
        )
    )
    if not job:
        raise HTTPException(403, 'Invalid or expired firmware download token')
    fw = await db.get(FirmwareFile, firmware_id)
    if not fw or not verify_stored_firmware_integrity(fw.storage_path, fw.sha256_checksum):
        raise HTTPException(404, 'Firmware binary missing or failed integrity verification')
    return FileResponse(fw.storage_path, filename=fw.filename, media_type='application/octet-stream')


# ── Hardware History ─────────────────────────────────────────────────────────


@router.get('/hardware-history')
async def hardware_history(
    charger_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'analytics.read')),
):
    alloc_q = select(PowerAllocation).order_by(PowerAllocation.id.desc()).limit(50)
    fw_q = select(FirmwareJob).order_by(FirmwareJob.id.desc()).limit(50)
    inc_q = select(StatusIncident).order_by(StatusIncident.id.desc()).limit(50)
    if charger_id:
        alloc_q = alloc_q.where(PowerAllocation.charger_id == charger_id)
        fw_q = fw_q.where(FirmwareJob.charger_id == charger_id)
        inc_q = inc_q.where(StatusIncident.charger_id == charger_id)

    allocs = (await db.scalars(alloc_q)).all()
    fw_jobs = (await db.scalars(fw_q)).all()
    incidents = (await db.scalars(inc_q)).all()

    return {
        'power_allocations': [
            {
                'id': a.id,
                'charger_id': a.charger_id,
                'connector_no': a.connector_no,
                'allocated_kw': a.allocated_kw,
                'requested_kw': a.requested_kw,
                'safety_state': a.safety_state,
                'profile_applied': a.profile_applied,
                'profile_status': a.profile_status,
                'created_at': a.created_at,
            }
            for a in allocs
        ],
        'firmware_jobs': [
            {
                'id': f.id,
                'charger_id': f.charger_id,
                'firmware_file_id': f.firmware_file_id,
                'state': f.state,
                'last_status': f.last_status,
                'started_at': f.started_at,
                'completed_at': f.completed_at,
            }
            for f in fw_jobs
        ],
        'incidents': [
            {
                'id': i.id,
                'charger_id': i.charger_id,
                'connector_no': i.connector_no,
                'status': i.status,
                'error_code': i.error_code,
                'started_at': i.started_at,
                'ended_at': i.ended_at,
                'duration': i.duration,
                'resolved': i.resolved,
            }
            for i in incidents
        ],
    }

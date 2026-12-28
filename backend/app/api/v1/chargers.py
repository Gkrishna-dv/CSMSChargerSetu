import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_admin, require_permission
from ...models import (
    Charger,
    ChargerConnectionEvent,
    ChargingSession,
    Connector,
    FirmwareFile,
    OcppCommandRecord,
    OcppLog,
    Station,
    StatusIncident,
    Tariff,
    TelemetrySample,
)
from ...ocpp.manager import manager
from ...ocpp.protocol import utc_now_iso
from ...schemas import ChargerCreate, ChargerCredentialsUpdate, ChargerUpdate, ConnectorUpdate
from ...services.session_service import session_to_dict

router = APIRouter(prefix='/chargers', tags=['chargers'])
password_hasher = PasswordHash.recommended()


def _charger_summary(c: Charger, station: Station | None, connectors: list[Connector] | None = None) -> dict:
    live_conn = manager.chargers.get(c.charger_id)
    is_online = live_conn is not None or bool(c.is_online)
    return {
        'id': c.charger_id,
        'charger_id': c.charger_id,
        'station_id': c.station_id,
        'station': station.name if station else '—',
        'latitude': station.latitude if station else 0,
        'longitude': station.longitude if station else 0,
        'tariff_id': c.tariff_id,
        'status': c.status,
        'is_online': is_online,
        'live_connected': live_conn is not None,
        'availability': c.availability,
        'power': f'{c.power_kw:g} kW',
        'power_kw': c.power_kw,
        'power_type': c.power_type,
        'connectors': len(connectors) if connectors is not None else c.connector_count,
        'connector_count': c.connector_count,
        'connector_statuses': [
            {
                'connector_no': x.connector_no,
                'status': x.status,
                'error_code': x.error_code,
                'power_kw': x.power_kw,
                'active_transaction_id': x.active_transaction_id,
            }
            for x in (connectors or [])
        ],
        'lastSeen': c.last_seen,
        'last_seen': c.last_seen,
        'last_heartbeat': c.last_heartbeat,
        'last_communication': c.last_communication,
        'energy': round(float(c.total_energy_kwh or 0), 3),
        'total_energy_kwh': round(float(c.total_energy_kwh or 0), 3),
        'latest_voltage_v': c.latest_voltage_v,
        'latest_current_a': c.latest_current_a,
        'latest_power_kw': c.latest_power_kw,
        'latest_soc_percent': c.latest_soc_percent,
        'fault_code': c.fault_code,
        'vendor_error_code': c.vendor_error_code,
        'fault_info': c.fault_info,
        'state': 'Commissioned' if (c.last_seen or is_online) else 'Registered',
        'model': c.model,
        'manufacturer': c.manufacturer,
        'serial_number': c.serial_number,
        'firmware_version': c.firmware_version,
        'ocpp_protocol': c.ocpp_protocol,
        'heartbeat_interval': c.heartbeat_interval,
        'auth_enabled': bool(c.auth_enabled),
        'has_auth_secret': bool(c.auth_secret_hash),
        'roaming_available': bool(c.roaming_available),
    }


def _connector_dict(x: Connector) -> dict:
    return {
        'id': x.id,
        'charger_id': x.charger_id,
        'connector_no': x.connector_no,
        'status': x.status,
        'availability': x.availability,
        'connector_type': x.connector_type,
        'current_type': x.current_type,
        'max_power_kw': x.max_power_kw,
        'mac_address': x.mac_address,
        'error_code': x.error_code,
        'vendor_error_code': x.vendor_error_code,
        'info': x.info,
        'active_transaction_id': x.active_transaction_id,
        'voltage_v': x.voltage_v,
        'current_a': x.current_a,
        'power_kw': x.power_kw,
        'soc_percent': x.soc_percent,
        'energy_wh': x.energy_wh,
        'last_status_at': x.last_status_at,
    }


@router.get('')
async def list_chargers(
    station_id: int | None = None,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'stations.manage', 'ocpp.operate', 'sessions.read', 'analytics.read')),
):
    q = select(Charger).order_by(Charger.id)
    if station_id is not None:
        q = q.where(Charger.station_id == station_id)
    if status:
        q = q.where(Charger.status == status)
    rows = (await db.scalars(q)).all()
    out = []
    for c in rows:
        station = await db.get(Station, c.station_id)
        connectors = (
            await db.scalars(select(Connector).where(Connector.charger_id == c.charger_id).order_by(Connector.connector_no))
        ).all()
        out.append(_charger_summary(c, station, list(connectors)))
    return out


@router.post('', status_code=201)
async def create_charger(
    payload: ChargerCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage')),
):
    cleaned_id = payload.charger_id.strip()
    if await db.scalar(select(Charger).where(Charger.charger_id == cleaned_id)):
        raise HTTPException(409, 'Charger ID already exists')
    station = await db.get(Station, payload.station_id)
    if station is None:
        raise HTTPException(404, f'Station {payload.station_id} not found.')
    if payload.tariff_id is not None and await db.get(Tariff, payload.tariff_id) is None:
        raise HTTPException(404, f'Tariff {payload.tariff_id} not found.')

    now = utc_now_iso()
    data = payload.model_dump(exclude={'auth_secret'})
    data['charger_id'] = cleaned_id
    secret_hash = password_hasher.hash(payload.auth_secret) if payload.auth_secret else ''
    charger = Charger(**data, auth_secret_hash=secret_hash, created_at=now, updated_at=now)
    db.add(charger)
    await db.flush()
    created_connectors = []
    for n in range(1, payload.connector_count + 1):
        conn = Connector(
            charger_id=charger.charger_id,
            connector_no=n,
            status='Offline',
            current_type=payload.power_type or 'DC',
            connector_type='CCS2' if (payload.power_type or 'DC').upper() == 'DC' else 'Type 2',
            max_power_kw=payload.power_kw,
            last_status_at=now,
        )
        db.add(conn)
        created_connectors.append(conn)
    await db.commit()
    await db.refresh(charger)
    return _charger_summary(charger, station, created_connectors)


@router.get('/{charger_id}')
async def charger_detail(
    charger_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'stations.manage', 'ocpp.operate', 'sessions.read', 'analytics.read')),
):
    c = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not c:
        raise HTTPException(404, 'Charger not found')
    station = await db.get(Station, c.station_id)
    tariff = await db.get(Tariff, c.tariff_id) if c.tariff_id else None
    connectors = (
        await db.scalars(select(Connector).where(Connector.charger_id == charger_id).order_by(Connector.connector_no))
    ).all()
    logs = (
        await db.scalars(select(OcppLog).where(OcppLog.charger_id == charger_id).order_by(OcppLog.id.desc()).limit(150))
    ).all()
    incidents = (
        await db.scalars(select(StatusIncident).where(StatusIncident.charger_id == charger_id).order_by(StatusIncident.id.desc()).limit(100))
    ).all()
    connections = (
        await db.scalars(
            select(ChargerConnectionEvent)
            .where(ChargerConnectionEvent.charger_id == charger_id)
            .order_by(ChargerConnectionEvent.id.desc())
            .limit(100)
        )
    ).all()
    telemetry = (
        await db.scalars(
            select(TelemetrySample)
            .where(TelemetrySample.charger_id == charger_id)
            .order_by(TelemetrySample.id.desc())
            .limit(120)
        )
    ).all()
    commands = (
        await db.scalars(
            select(OcppCommandRecord)
            .where(OcppCommandRecord.charger_id == charger_id)
            .order_by(OcppCommandRecord.id.desc())
            .limit(100)
        )
    ).all()
    sessions = (
        await db.scalars(
            select(ChargingSession)
            .where(ChargingSession.charger_id == charger_id)
            .order_by(ChargingSession.id.desc())
            .limit(100)
        )
    ).all()
    firmware = (await db.scalars(select(FirmwareFile).where(FirmwareFile.charger_id == charger_id))).all()
    try:
        configuration = json.loads(c.configuration_json or '{}')
    except json.JSONDecodeError:
        configuration = {}
    live_conn = manager.chargers.get(c.charger_id)
    total_revenue = sum(float(s.amount_inr or 0) for s in sessions)

    return {
        'charger': {
            **_charger_summary(c, station, list(connectors)),
            'charge_point_serial_number': c.charge_point_serial_number,
            'charge_box_serial_number': c.charge_box_serial_number,
            'iccid': c.iccid,
            'imsi': c.imsi,
            'meter_type': c.meter_type,
            'meter_serial_number': c.meter_serial_number,
            'manufacturing_date': c.manufacturing_date,
            'warranty_period': c.warranty_period,
            'service_contact_number': c.service_contact_number,
            'created_at': c.created_at,
            'updated_at': c.updated_at,
            'configuration': configuration,
            'tariff': {'id': tariff.id, 'name': tariff.name, 'selling_price': tariff.selling_price} if tariff else None,
            'revenue_inr': round(total_revenue, 2),
            'connected_since': live_conn.connected_at if live_conn else '',
            'remote_address': live_conn.remote_address if live_conn else '',
            'subprotocol': live_conn.subprotocol if live_conn else c.ocpp_protocol,
        },
        'connectors': [_connector_dict(x) for x in connectors],
        'logs': [
            {
                'id': x.id,
                'timestamp': x.timestamp,
                'time': x.timestamp,
                'level': x.level,
                'action': x.action,
                'direction': x.direction,
                'message_id': x.message_id,
                'frame_type': x.frame_type,
                'status': x.status,
                'error_code': x.error_code,
                'error_description': x.error_description,
                'duration_ms': x.duration_ms,
                'message': x.message,
            }
            for x in logs
        ],
        'incidents': [
            {
                'id': x.id,
                'connector_no': x.connector_no,
                'status': x.status,
                'error_code': x.error_code,
                'vendor_error_code': x.vendor_error_code,
                'info': x.info,
                'started_at': x.started_at,
                'ended_at': x.ended_at,
                'duration': x.duration,
                'resolved': x.resolved,
            }
            for x in incidents
        ],
        'connections': [
            {
                'id': x.id,
                'event_type': x.event_type,
                'connection_id': x.connection_id,
                'remote_address': x.remote_address,
                'subprotocol': x.subprotocol,
                'close_code': x.close_code,
                'reason': x.reason,
                'connected_at': x.connected_at,
                'disconnected_at': x.disconnected_at,
                'duration_seconds': x.duration_seconds,
            }
            for x in connections
        ],
        'telemetry': [
            {
                'id': t.id,
                'connector_no': t.connector_no,
                'transaction_id': t.transaction_id,
                'timestamp': t.timestamp,
                'voltage_v': t.voltage_v,
                'current_a': t.current_a,
                'power_kw': t.power_kw,
                'energy_wh': t.energy_wh,
                'soc_percent': t.soc_percent,
                'temperature_c': t.temperature_c,
            }
            for t in reversed(telemetry)
        ],
        'commands': [
            {
                'id': cmd.id,
                'message_id': cmd.message_id,
                'action': cmd.action,
                'request': cmd.request_json,
                'status': cmd.status,
                'response': cmd.response_json,
                'error_code': cmd.error_code,
                'error_description': cmd.error_description,
                'initiated_by': cmd.initiated_by,
                'created_at': cmd.created_at,
                'responded_at': cmd.responded_at,
                'duration_ms': cmd.duration_ms,
            }
            for cmd in commands
        ],
        'sessions': [session_to_dict(s) for s in sessions],
        'firmware': [
            {'filename': f.filename, 'status': f.status, 'notes': f.notes, 'uploaded_at': f.uploaded_at}
            for f in firmware
        ],
    }


@router.put('/{charger_id}')
async def update_charger(
    charger_id: str,
    payload: ChargerUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    updates = payload.model_dump(exclude_unset=True)
    if 'station_id' in updates and updates['station_id'] is not None:
        if await db.get(Station, updates['station_id']) is None:
            raise HTTPException(404, f"Station {updates['station_id']} not found.")
    if 'tariff_id' in updates and updates['tariff_id'] is not None:
        if await db.get(Tariff, updates['tariff_id']) is None:
            raise HTTPException(404, f"Tariff {updates['tariff_id']} not found.")
    for field, value in updates.items():
        setattr(charger, field, value)
    charger.updated_at = utc_now_iso()
    await db.commit()
    await db.refresh(charger)
    station = await db.get(Station, charger.station_id)
    connectors = (
        await db.scalars(select(Connector).where(Connector.charger_id == charger_id).order_by(Connector.connector_no))
    ).all()
    return _charger_summary(charger, station, list(connectors))


@router.delete('/{charger_id}', status_code=204)
async def delete_charger(
    charger_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    if charger_id in manager.chargers:
        await manager.disconnect_charger(charger_id, reason='Charger deleted by administrator')
    await db.execute(delete(TelemetrySample).where(TelemetrySample.charger_id == charger_id))
    await db.execute(delete(OcppCommandRecord).where(OcppCommandRecord.charger_id == charger_id))
    await db.execute(delete(Connector).where(Connector.charger_id == charger_id))
    await db.delete(charger)
    await db.commit()


@router.post('/{charger_id}/credentials')
async def update_charger_credentials(
    charger_id: str,
    payload: ChargerCredentialsUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    charger.auth_enabled = payload.auth_enabled
    if payload.clear_secret:
        charger.auth_secret_hash = ''
    elif payload.secret:
        if len(payload.secret) < 8:
            raise HTTPException(422, 'Device auth secret must be at least 8 characters.')
        charger.auth_secret_hash = password_hasher.hash(payload.secret)
    charger.updated_at = utc_now_iso()
    await db.commit()
    return {
        'charger_id': charger.charger_id,
        'auth_enabled': charger.auth_enabled,
        'has_auth_secret': bool(charger.auth_secret_hash),
    }


@router.get('/{charger_id}/connectors')
async def list_connectors(
    charger_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'sessions.read', 'analytics.read')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    rows = (
        await db.scalars(select(Connector).where(Connector.charger_id == charger_id).order_by(Connector.connector_no))
    ).all()
    return [_connector_dict(x) for x in rows]


@router.put('/{charger_id}/connectors/{connector_no}')
async def update_connector(
    charger_id: str,
    connector_no: int,
    payload: ConnectorUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage')),
):
    connector = await db.scalar(
        select(Connector).where(Connector.charger_id == charger_id, Connector.connector_no == connector_no)
    )
    if not connector:
        raise HTTPException(404, 'Connector not found')
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(connector, field, value)
    await db.commit()
    await db.refresh(connector)
    return _connector_dict(connector)


@router.get('/{charger_id}/telemetry')
async def get_charger_telemetry(
    charger_id: str,
    connector_no: int | None = None,
    transaction_id: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'sessions.read', 'analytics.read')),
):
    q = select(TelemetrySample).where(TelemetrySample.charger_id == charger_id)
    if connector_no is not None:
        q = q.where(TelemetrySample.connector_no == connector_no)
    if transaction_id:
        q = q.where(TelemetrySample.transaction_id == transaction_id)
    rows = (await db.scalars(q.order_by(TelemetrySample.id.desc()).limit(limit))).all()
    return [
        {
            'id': r.id,
            'connector_no': r.connector_no,
            'transaction_id': r.transaction_id,
            'timestamp': r.timestamp,
            'voltage_v': r.voltage_v,
            'current_a': r.current_a,
            'power_kw': r.power_kw,
            'energy_wh': r.energy_wh,
            'soc_percent': r.soc_percent,
            'temperature_c': r.temperature_c,
        }
        for r in reversed(rows)
    ]


@router.get('/{charger_id}/connections')
async def get_charger_connections(
    charger_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'analytics.read')),
):
    rows = (
        await db.scalars(
            select(ChargerConnectionEvent)
            .where(ChargerConnectionEvent.charger_id == charger_id)
            .order_by(ChargerConnectionEvent.id.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            'id': x.id,
            'event_type': x.event_type,
            'connection_id': x.connection_id,
            'remote_address': x.remote_address,
            'subprotocol': x.subprotocol,
            'close_code': x.close_code,
            'reason': x.reason,
            'connected_at': x.connected_at,
            'disconnected_at': x.disconnected_at,
            'duration_seconds': x.duration_seconds,
        }
        for x in rows
    ]


@router.post('/{charger_id}/tariff')
async def assign_charger_tariff(
    charger_id: str,
    tariff_id: int | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'tariffs.manage')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    if tariff_id is not None and await db.get(Tariff, tariff_id) is None:
        raise HTTPException(404, 'Tariff not found')
    charger.tariff_id = tariff_id
    charger.updated_at = utc_now_iso()
    await db.commit()
    return {'charger_id': charger.charger_id, 'tariff_id': charger.tariff_id}


@router.post('/{charger_id}/firmware', status_code=201)
async def upload_firmware(
    charger_id: str,
    file: UploadFile = File(...),
    notes: str = Form(''),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage')),
):
    if not await db.scalar(select(Charger).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    if file.size and file.size > 20 * 1024 * 1024:
        raise HTTPException(413, 'Firmware file exceeds 20 MiB')
    row = FirmwareFile(
        charger_id=charger_id,
        filename=file.filename or 'firmware.bin',
        notes=notes,
        status='Uploaded · metadata only',
        uploaded_at=datetime.now(timezone.utc).isoformat(),
    )
    db.add(row)
    await db.commit()
    return {'id': row.id, 'filename': row.filename, 'status': row.status}

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import Charger, ChargingSession, Connector, Partner, Station
from ...ocpp.protocol import utc_now_iso
from ...schemas import StationCreate, StationUpdate
from ...services.session_service import session_to_dict

router = APIRouter(prefix='/stations', tags=['stations'])


@router.get('')
async def list_stations(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('stations.manage', 'chargers.manage', 'analytics.read', 'ocpp.operate')),
):
    stations = (await db.scalars(select(Station).order_by(Station.id))).all()
    result = []
    for s in stations:
        chargers = (await db.scalars(select(Charger).where(Charger.station_id == s.id))).all()
        online_count = sum(1 for c in chargers if c.is_online)
        faulted_count = sum(1 for c in chargers if c.status == 'Faulted' or (c.fault_code and c.fault_code != 'NoError'))
        charger_ids = [c.charger_id for c in chargers]
        connector_count = 0
        if charger_ids:
            connector_count = await db.scalar(
                select(func.count()).select_from(Connector).where(Connector.charger_id.in_(charger_ids))
            ) or 0
        energy = await db.scalar(select(func.sum(ChargingSession.energy_kwh)).where(ChargingSession.station_id == s.id)) or 0
        revenue = await db.scalar(select(func.sum(ChargingSession.amount_inr)).where(ChargingSession.station_id == s.id)) or 0
        result.append({
            'id': s.id,
            'partner_id': s.partner_id,
            'name': s.name,
            'chargers': len(chargers),
            'online_chargers': online_count,
            'faulted_chargers': faulted_count,
            'connectors': connector_count,
            'energy': round(float(energy), 3),
            'status': s.status,
            'location': s.city,
            'city': s.city,
            'state': s.state,
            'country': s.country,
            'postal_code': s.postal_code,
            'timezone': s.timezone,
            'revenue': round(float(revenue), 2),
            'latitude': s.latitude,
            'longitude': s.longitude,
            'address': s.address,
            'onsite_person_name': s.onsite_person_name,
            'onsite_contact': s.onsite_contact,
            'emergency_contact': s.emergency_contact,
            'operating_hours': s.operating_hours,
        })
    return result


@router.post('', status_code=201)
async def create_station(
    payload: StationCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('stations.manage')),
):
    data = payload.model_dump()
    if data['partner_id'] is not None:
        partner = await db.get(Partner, data['partner_id'])
        if partner is None:
            raise HTTPException(404, f"Partner {data['partner_id']} not found.")
    now = utc_now_iso()
    station = Station(**data, created_at=now, updated_at=now)
    db.add(station)
    await db.commit()
    await db.refresh(station)
    return {
        'id': station.id,
        'partner_id': station.partner_id,
        'name': station.name,
        'status': station.status,
        'city': station.city,
        'location': station.city,
        'latitude': station.latitude,
        'longitude': station.longitude,
        'address': station.address,
        'chargers': 0,
        'online_chargers': 0,
        'energy': 0,
        'revenue': 0,
    }


@router.get('/{station_id}')
async def station_detail(
    station_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('stations.manage', 'chargers.manage', 'analytics.read', 'ocpp.operate')),
):
    s = await db.get(Station, station_id)
    if not s:
        raise HTTPException(404, 'Station not found')
    chargers = (await db.scalars(select(Charger).where(Charger.station_id == station_id).order_by(Charger.id))).all()
    sessions = (
        await db.scalars(
            select(ChargingSession)
            .where(ChargingSession.station_id == station_id)
            .order_by(ChargingSession.id.desc())
            .limit(100)
        )
    ).all()
    live_sessions = sum(1 for t in sessions if t.status in {'Charging', 'Stopping'})
    total_energy = sum(float(t.energy_kwh or 0) for t in sessions)
    total_revenue = sum(float(t.amount_inr or 0) for t in sessions)
    return {
        'station': {
            'id': s.id,
            'partner_id': s.partner_id,
            'name': s.name,
            'address': s.address,
            'city': s.city,
            'state': s.state,
            'country': s.country,
            'postal_code': s.postal_code,
            'timezone': s.timezone,
            'latitude': s.latitude,
            'longitude': s.longitude,
            'onsite_person_name': s.onsite_person_name,
            'onsite_contact': s.onsite_contact,
            'emergency_contact': s.emergency_contact,
            'status': s.status,
            'operating_hours': s.operating_hours,
            'amenities': s.amenities,
            'documents': s.documents,
            'charger_count': len(chargers),
            'online_chargers': sum(1 for c in chargers if c.is_online),
            'live_sessions': live_sessions,
            'total_energy_kwh': round(total_energy, 3),
            'total_revenue_inr': round(total_revenue, 2),
        },
        'chargers': [
            {
                'charger_id': c.charger_id,
                'model': c.model,
                'manufacturer': c.manufacturer,
                'power_kw': c.power_kw,
                'power': f'{c.power_kw:g} kW',
                'power_type': c.power_type,
                'connectors': c.connector_count,
                'is_online': c.is_online,
                'last_seen': c.last_seen,
                'last_heartbeat': c.last_heartbeat,
                'status': c.status,
                'fault_code': c.fault_code,
            }
            for c in chargers
        ],
        'sessions': [session_to_dict(t) for t in sessions],
    }


@router.put('/{station_id}')
async def update_station(
    station_id: int,
    payload: StationUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('stations.manage')),
):
    station = await db.get(Station, station_id)
    if not station:
        raise HTTPException(404, 'Station not found')
    updates = payload.model_dump(exclude_unset=True)
    if 'partner_id' in updates and updates['partner_id'] is not None:
        if await db.get(Partner, updates['partner_id']) is None:
            raise HTTPException(404, f"Partner {updates['partner_id']} not found.")
    for field, value in updates.items():
        setattr(station, field, value)
    station.updated_at = utc_now_iso()
    await db.commit()
    await db.refresh(station)
    return {'id': station.id, 'name': station.name, 'status': station.status, 'city': station.city}


@router.delete('/{station_id}', status_code=204)
async def delete_station(
    station_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('stations.manage')),
):
    station = await db.get(Station, station_id)
    if not station:
        raise HTTPException(404, 'Station not found')
    charger_count = await db.scalar(
        select(func.count()).select_from(Charger).where(Charger.station_id == station_id)
    ) or 0
    if charger_count > 0:
        raise HTTPException(409, 'Cannot delete a station that still has chargers assigned. Remove or reassign them first.')
    await db.delete(station)
    await db.commit()

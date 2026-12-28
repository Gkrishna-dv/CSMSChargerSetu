from collections import Counter
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import Charger, ChargingSession, Connector, StatusIncident
from ...ocpp.manager import manager
from ...ocpp.protocol import parse_iso_utc, utc_now_iso

router = APIRouter(prefix='/monitoring', tags=['monitoring'])


@router.get('/overview')
async def monitoring_overview(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'ocpp.operate', 'sessions.read')),
):
    chargers = (await db.scalars(select(Charger))).all()
    connectors = (await db.scalars(select(Connector))).all()
    active_sessions = (
        await db.scalars(
            select(ChargingSession).where(ChargingSession.status.in_(['Charging', 'Stopping', 'Starting']))
        )
    ).all()
    interrupted_sessions = (
        await db.scalars(select(ChargingSession).where(ChargingSession.interrupted.is_(True)))
    ).all()
    open_faults = (
        await db.scalars(
            select(StatusIncident)
            .where(StatusIncident.status == 'Faulted', StatusIncident.resolved.is_(False))
            .order_by(StatusIncident.id.desc())
        )
    ).all()

    online_count = sum(1 for c in chargers if c.charger_id in manager.chargers or c.is_online)
    offline_count = max(0, len(chargers) - online_count)
    faulted_chargers = sum(1 for c in chargers if c.status == 'Faulted' or (c.fault_code and c.fault_code != 'NoError'))
    live_power_kw = round(sum(float(c.latest_power_kw or 0.0) for c in chargers if c.is_online or c.charger_id in manager.chargers), 2)

    connector_counts = Counter(c.status or 'Unknown' for c in connectors)
    return {
        'total_chargers': len(chargers),
        'online_chargers': online_count,
        'offline_chargers': offline_count,
        'live_ws_connections': len(manager.chargers),
        'faulted_chargers': faulted_chargers,
        'active_sessions': len(active_sessions),
        'interrupted_sessions': len(interrupted_sessions),
        'live_power_kw': live_power_kw,
        'total_connectors': len(connectors),
        'connector_breakdown': dict(connector_counts),
        'open_faults_count': len(open_faults),
        'open_faults': [
            {
                'id': f.id,
                'charger_id': f.charger_id,
                'connector_no': f.connector_no,
                'status': f.status,
                'error_code': f.error_code,
                'vendor_error_code': f.vendor_error_code,
                'info': f.info,
                'started_at': f.started_at,
            }
            for f in open_faults[:20]
        ],
    }


@router.get('/faults')
async def list_faults(
    resolved: bool | None = None,
    charger_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'ocpp.operate', 'tickets.manage')),
):
    q = select(StatusIncident).order_by(StatusIncident.id.desc())
    if resolved is not None:
        q = q.where(StatusIncident.resolved.is_(resolved))
    if charger_id:
        q = q.where(StatusIncident.charger_id == charger_id)
    rows = (await db.scalars(q.limit(limit))).all()
    return [
        {
            'id': f.id,
            'charger_id': f.charger_id,
            'connector_no': f.connector_no,
            'status': f.status,
            'error_code': f.error_code,
            'vendor_error_code': f.vendor_error_code,
            'info': f.info,
            'started_at': f.started_at,
            'ended_at': f.ended_at,
            'duration': f.duration,
            'resolved': f.resolved,
        }
        for f in rows
    ]


@router.post('/faults/{incident_id}/resolve')
async def resolve_fault(
    incident_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('chargers.manage', 'ocpp.operate', 'tickets.manage')),
):
    inc = await db.get(StatusIncident, incident_id)
    if not inc:
        raise HTTPException(404, 'Incident not found')
    now_iso = utc_now_iso()
    inc.resolved = True
    if not inc.ended_at:
        inc.ended_at = now_iso
        s_dt = parse_iso_utc(inc.started_at)
        e_dt = parse_iso_utc(now_iso)
        if s_dt and e_dt:
            secs = max(0, int((e_dt - s_dt).total_seconds()))
            inc.duration = f'{secs}s' if secs < 60 else f'{secs // 60}m {secs % 60}s'
    await db.commit()
    return {'id': inc.id, 'resolved': True, 'ended_at': inc.ended_at, 'duration': inc.duration}

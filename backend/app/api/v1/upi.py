from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import Charger, ChargingSession, InvoiceRecord, Station, Tariff, TariffSchedule, TelemetrySample
from ...models.auth import UserAccount
from ...ocpp.manager import manager
from ...schemas import SessionRecoverRequest, TariffCreate, TariffUpdate
from ...services.billing_service import calculate_billing, generate_invoice_for_session, invoice_to_dict, resolve_tariff_for_charger
from ...services.session_service import recover_interrupted_session, session_to_dict

router = APIRouter(tags=['sessions and tariffs'])


class TariffScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    days_of_week: str = Field(default='0,1,2,3,4,5,6', max_length=64)
    start_hour: int = Field(default=0, ge=0, le=23)
    end_hour: int = Field(default=24, ge=1, le=24)
    per_kwh_rate: float = Field(ge=0)
    per_minute_rate: float = Field(default=0.0, ge=0)
    active: bool = True


class BillingPreviewRequest(BaseModel):
    tariff_id: int | None = None
    charger_id: str | None = None
    energy_kwh: float = Field(ge=0)
    duration_minutes: float = Field(ge=0)
    idle_minutes: float = Field(default=0.0, ge=0)
    started_at: str | None = None


class InvoiceCreateRequest(BaseModel):
    idle_minutes: float = Field(default=0.0, ge=0)
    order_id: str = ''


@router.get('/sessions')
async def list_sessions(
    mode: str = 'all',
    status: str | None = None,
    charger_id: str | None = None,
    station_id: int | None = None,
    id_tag: str | None = None,
    interrupted: bool | None = None,
    limit: int = 500,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'ocpp.operate', 'chargers.manage')),
):
    q = select(ChargingSession).order_by(ChargingSession.id.desc()).limit(min(limit, 1000))
    if mode == 'roaming':
        q = q.where(ChargingSession.roaming.is_(True))
    elif mode == 'direct':
        q = q.where(ChargingSession.roaming.is_(False))
    if status:
        q = q.where(ChargingSession.status == status)
    if charger_id:
        q = q.where(ChargingSession.charger_id == charger_id)
    if station_id is not None:
        q = q.where(ChargingSession.station_id == station_id)
    if id_tag:
        q = q.where(func.lower(ChargingSession.id_tag) == id_tag.strip().lower())
    if interrupted is not None:
        q = q.where(ChargingSession.interrupted.is_(interrupted))
    rows = (await db.scalars(q)).all()
    return [session_to_dict(s) for s in rows]


@router.get('/sessions/{session_id}')
async def get_session_detail(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'ocpp.operate', 'chargers.manage')),
):
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id))
    if session is None and session_id.isdigit():
        session = await db.scalar(
            select(ChargingSession).where(
                (ChargingSession.ocpp_transaction_id == int(session_id)) | (ChargingSession.id == int(session_id))
            )
        )
    if session is None:
        raise HTTPException(404, 'Charging session not found')

    samples = (
        await db.scalars(
            select(TelemetrySample)
            .where(TelemetrySample.transaction_id == session.transaction_id)
            .order_by(TelemetrySample.id.asc())
            .limit(500)
        )
    ).all()
    return {
        'session': session_to_dict(session),
        'telemetry': [
            {
                'timestamp': t.timestamp,
                'voltage_v': t.voltage_v,
                'current_a': t.current_a,
                'power_kw': t.power_kw,
                'energy_wh': t.energy_wh,
                'soc_percent': t.soc_percent,
                'temperature_c': t.temperature_c,
            }
            for t in samples
        ],
    }


@router.post('/sessions/{session_id}/stop')
async def remote_stop_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id))
    if session is None:
        raise HTTPException(404, 'Charging session not found')
    if session.status == 'Completed':
        raise HTTPException(409, 'Session is already completed.')
    if session.ocpp_transaction_id is None:
        raise HTTPException(409, 'Session has no confirmed OCPP transactionId yet.')

    # Waits for real charger CALLRESULT. Status transitions to Stopping on Accepted,
    # and ONLY to Completed when the charger sends StopTransaction.
    result = await manager.send_command(
        session.charger_id,
        'RemoteStopTransaction',
        {'transactionId': int(session.ocpp_transaction_id)},
        initiated_by=user.username,
    )
    await db.refresh(session)
    return {
        'session_id': session.transaction_id,
        'ocpp_transaction_id': session.ocpp_transaction_id,
        'session_status': session.status,
        'command_status': result.get('status'),
        'confirmed': bool(result.get('confirmed', False)),
        'response': result,
    }


@router.post('/sessions/{session_id}/recover')
async def recover_session(
    session_id: str,
    payload: SessionRecoverRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('ocpp.operate', 'chargers.manage')),
):
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id))
    if session is None:
        raise HTTPException(404, 'Charging session not found')
    if session.status == 'Completed':
        return {'session': session_to_dict(session), 'message': 'Session is already completed.'}
    recovered = await recover_interrupted_session(
        db,
        session,
        meter_stop_wh=payload.meter_stop_wh,
        reason=payload.reason,
    )
    return {'session': session_to_dict(recovered), 'message': 'Session recovered and finalized.'}


@router.get('/tariffs')
async def list_tariffs(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage', 'chargers.manage', 'sessions.read', 'analytics.read')),
):
    rows = (await db.scalars(select(Tariff).order_by(Tariff.id))).all()
    out = []
    for t in rows:
        assigned_count = await db.scalar(
            select(func.count()).select_from(Charger).where(Charger.tariff_id == t.id)
        ) or 0
        sched_count = await db.scalar(
            select(func.count()).select_from(TariffSchedule).where(TariffSchedule.tariff_id == t.id)
        ) or 0
        station = await db.get(Station, t.station_id) if t.station_id else None
        out.append({
            'id': t.id,
            'name': t.name,
            'station_id': t.station_id,
            'station_name': station.name if station else 'Network-wide',
            'selling_price': t.selling_price,
            'base_rate': t.base_rate,
            'electricity_rate': t.electricity_rate,
            'per_minute_rate': t.per_minute_rate,
            'session_fee': t.session_fee,
            'idle_fee_per_min': t.idle_fee_per_min,
            'idle_grace_minutes': t.idle_grace_minutes,
            'gst_percent': t.gst_percent,
            'chargers': assigned_count,
            'charger_count': assigned_count,
            'schedules': f'{sched_count} rule(s)' if sched_count else '—',
            'schedules_count': sched_count,
        })
    return out


@router.post('/tariffs', status_code=201)
async def create_tariff(
    payload: TariffCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage')),
):
    if payload.station_id is not None and await db.get(Station, payload.station_id) is None:
        raise HTTPException(404, 'Station not found')
    tariff = Tariff(**payload.model_dump())
    db.add(tariff)
    await db.commit()
    await db.refresh(tariff)
    return {
        'id': tariff.id,
        'name': tariff.name,
        'station_id': tariff.station_id,
        'selling_price': tariff.selling_price,
        'base_rate': tariff.base_rate,
        'electricity_rate': tariff.electricity_rate,
        'per_minute_rate': tariff.per_minute_rate,
        'session_fee': tariff.session_fee,
        'idle_fee_per_min': tariff.idle_fee_per_min,
        'idle_grace_minutes': tariff.idle_grace_minutes,
        'gst_percent': tariff.gst_percent,
        'chargers': 0,
    }


@router.put('/tariffs/{tariff_id}')
async def update_tariff(
    tariff_id: int,
    payload: TariffUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage')),
):
    tariff = await db.get(Tariff, tariff_id)
    if not tariff:
        raise HTTPException(404, 'Tariff not found')
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(tariff, field, value)
    await db.commit()
    await db.refresh(tariff)
    return {'id': tariff.id, 'name': tariff.name, 'selling_price': tariff.selling_price}


@router.delete('/tariffs/{tariff_id}', status_code=204)
async def delete_tariff(
    tariff_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage')),
):
    tariff = await db.get(Tariff, tariff_id)
    if not tariff:
        raise HTTPException(404, 'Tariff not found')
    in_use = await db.scalar(select(func.count()).select_from(Charger).where(Charger.tariff_id == tariff_id)) or 0
    if in_use > 0:
        raise HTTPException(409, 'Cannot delete tariff while assigned to chargers.')
    await db.delete(tariff)
    await db.commit()


@router.get('/tariffs/{tariff_id}/schedules')
async def list_tariff_schedules(
    tariff_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage', 'sessions.read', 'analytics.read')),
):
    rows = (await db.scalars(select(TariffSchedule).where(TariffSchedule.tariff_id == tariff_id).order_by(TariffSchedule.id))).all()
    return [
        {
            'id': s.id,
            'tariff_id': s.tariff_id,
            'name': s.name,
            'days_of_week': s.days_of_week,
            'start_hour': s.start_hour,
            'end_hour': s.end_hour,
            'per_kwh_rate': s.per_kwh_rate,
            'per_minute_rate': s.per_minute_rate,
            'active': s.active,
        }
        for s in rows
    ]


@router.post('/tariffs/{tariff_id}/schedules', status_code=201)
async def create_tariff_schedule(
    tariff_id: int,
    payload: TariffScheduleCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage')),
):
    if not await db.get(Tariff, tariff_id):
        raise HTTPException(404, 'Tariff not found')
    sch = TariffSchedule(tariff_id=tariff_id, **payload.model_dump())
    db.add(sch)
    await db.commit()
    await db.refresh(sch)
    return {'id': sch.id, 'tariff_id': sch.tariff_id, 'name': sch.name, 'per_kwh_rate': sch.per_kwh_rate}


@router.delete('/tariffs/{tariff_id}/schedules/{schedule_id}', status_code=204)
async def delete_tariff_schedule(
    tariff_id: int,
    schedule_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage')),
):
    sch = await db.get(TariffSchedule, schedule_id)
    if not sch or sch.tariff_id != tariff_id:
        raise HTTPException(404, 'Schedule not found')
    await db.delete(sch)
    await db.commit()


@router.post('/billing/preview')
async def preview_billing(
    payload: BillingPreviewRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('tariffs.manage', 'sessions.read', 'analytics.read')),
):
    tariff = await db.get(Tariff, payload.tariff_id) if payload.tariff_id else None
    if tariff is None and payload.charger_id:
        charger = await db.scalar(select(Charger).where(Charger.charger_id == payload.charger_id))
        if charger:
            tariff = await resolve_tariff_for_charger(db, charger)
    return await calculate_billing(
        db,
        tariff=tariff,
        energy_kwh=payload.energy_kwh,
        duration_minutes=payload.duration_minutes,
        idle_minutes=payload.idle_minutes,
        started_at=payload.started_at,
    )


@router.get('/invoices')
async def list_invoices(
    customer_mobile: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'tariffs.manage')),
):
    q = select(InvoiceRecord).order_by(InvoiceRecord.id.desc()).limit(200)
    if customer_mobile:
        q = q.where(InvoiceRecord.customer_mobile == customer_mobile)
    rows = (await db.scalars(q)).all()
    return [invoice_to_dict(x) for x in rows]


@router.get('/invoices/{invoice_no}')
async def get_invoice(
    invoice_no: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'tariffs.manage')),
):
    inv = await db.scalar(select(InvoiceRecord).where(InvoiceRecord.invoice_no == invoice_no))
    if not inv:
        raise HTTPException(404, 'Invoice not found')
    return invoice_to_dict(inv)


@router.post('/invoices/from-session/{session_id}', status_code=201)
async def create_session_invoice(
    session_id: str,
    payload: InvoiceCreateRequest | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'tariffs.manage')),
):
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id))
    if not session:
        raise HTTPException(404, 'Charging session not found')
    body = payload or InvoiceCreateRequest()
    inv = await generate_invoice_for_session(db, session, idle_minutes=body.idle_minutes, order_id=body.order_id)
    return invoice_to_dict(inv)

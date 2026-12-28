"""Tariff resolution, time-of-day schedules, tax calculation, and customer GST invoice generation."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from secrets import token_hex
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Charger, ChargingSession, CustomerProfile, InvoiceRecord, Tariff, TariffSchedule
from ..ocpp.protocol import parse_iso_utc, utc_now_iso


def _d(val: float | int | str | Decimal) -> Decimal:
    return Decimal(str(val or 0))


def _r2(val: Decimal) -> float:
    return float(val.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


async def resolve_tariff_for_charger(db: AsyncSession, charger: Charger) -> Tariff | None:
    if charger.tariff_id:
        t = await db.get(Tariff, charger.tariff_id)
        if t is not None:
            return t
    station_tariff = await db.scalar(select(Tariff).where(Tariff.station_id == charger.station_id).order_by(Tariff.id))
    return station_tariff


async def resolve_schedule(db: AsyncSession, tariff_id: int, at_dt: datetime) -> TariffSchedule | None:
    schedules = (
        await db.scalars(
            select(TariffSchedule).where(TariffSchedule.tariff_id == tariff_id, TariffSchedule.active.is_(True))
        )
    ).all()
    weekday = str(at_dt.weekday())
    hour = at_dt.hour
    for sch in schedules:
        days = {d.strip() for d in (sch.days_of_week or '').split(',') if d.strip()}
        if days and weekday not in days:
            continue
        if sch.start_hour <= sch.end_hour:
            if sch.start_hour <= hour < sch.end_hour:
                return sch
        else:
            # Overnight schedule (e.g., 22 to 6)
            if hour >= sch.start_hour or hour < sch.end_hour:
                return sch
    return None


async def calculate_billing(
    db: AsyncSession,
    *,
    tariff: Tariff | None,
    energy_kwh: float,
    duration_minutes: float,
    idle_minutes: float = 0.0,
    started_at: str | None = None,
) -> dict[str, Any]:
    """Calculate itemized EV charging bill using Decimal arithmetic."""
    at_dt = parse_iso_utc(started_at) or datetime.now(timezone.utc)
    per_kwh = _d(tariff.selling_price if tariff else 0)
    per_min = _d(tariff.per_minute_rate if tariff else 0)
    session_fee = _d(tariff.session_fee if tariff else 0)
    idle_rate = _d(tariff.idle_fee_per_min if tariff else 0)
    grace = int(tariff.idle_grace_minutes if tariff else 10)
    gst_pct = _d(tariff.gst_percent if tariff else 18.0)

    schedule_name = ''
    if tariff is not None:
        sch = await resolve_schedule(db, tariff.id, at_dt)
        if sch is not None:
            per_kwh = _d(sch.per_kwh_rate)
            per_min = _d(sch.per_minute_rate)
            schedule_name = sch.name

    billable_idle = max(Decimal('0'), _d(idle_minutes) - _d(grace))
    energy_charge = _d(energy_kwh) * per_kwh
    time_charge = _d(duration_minutes) * per_min
    idle_charge = billable_idle * idle_rate
    subtotal = energy_charge + time_charge + session_fee + idle_charge
    tax = (subtotal * gst_pct) / Decimal('100')
    cgst = tax / Decimal('2')
    sgst = tax - cgst
    total = subtotal + tax

    return {
        'tariff_id': tariff.id if tariff else None,
        'tariff_name': tariff.name if tariff else 'Unassigned',
        'schedule_applied': schedule_name,
        'per_kwh_rate': float(per_kwh),
        'per_minute_rate': float(per_min),
        'energy_kwh': round(float(energy_kwh), 3),
        'duration_minutes': round(float(duration_minutes), 2),
        'idle_minutes': round(float(idle_minutes), 2),
        'billable_idle_minutes': round(float(billable_idle), 2),
        'energy_charge_inr': _r2(energy_charge),
        'time_charge_inr': _r2(time_charge),
        'session_fee_inr': _r2(session_fee),
        'idle_fee_inr': _r2(idle_charge),
        'subtotal_inr': _r2(subtotal),
        'gst_percent': float(gst_pct),
        'cgst_inr': _r2(cgst),
        'sgst_inr': _r2(sgst),
        'tax_inr': _r2(tax),
        'total_inr': _r2(total),
    }


async def generate_invoice_for_session(
    db: AsyncSession,
    session: ChargingSession,
    *,
    idle_minutes: float = 0.0,
    order_id: str = '',
) -> InvoiceRecord:
    existing = await db.scalar(select(InvoiceRecord).where(InvoiceRecord.session_id == session.transaction_id))
    if existing is not None:
        return existing

    charger = await db.scalar(select(Charger).where(Charger.charger_id == session.charger_id))
    tariff = await db.get(Tariff, session.tariff_id) if session.tariff_id else (
        await resolve_tariff_for_charger(db, charger) if charger else None
    )
    customer = None
    if session.mobile:
        customer = await db.scalar(select(CustomerProfile).where(CustomerProfile.mobile == session.mobile))

    duration_min = round(float(session.duration_seconds or 0) / 60.0, 2)
    bill = await calculate_billing(
        db,
        tariff=tariff,
        energy_kwh=float(session.energy_kwh or 0),
        duration_minutes=duration_min,
        idle_minutes=idle_minutes,
        started_at=session.started_at,
    )

    now_dt = datetime.now(timezone.utc)
    inv_no = f"CSINV-{now_dt.strftime('%Y%m')}-{token_hex(3).upper()}"
    inv = InvoiceRecord(
        invoice_no=inv_no,
        session_id=session.transaction_id,
        order_id=order_id,
        customer_id=customer.id if customer else None,
        customer_mobile=session.mobile or (customer.mobile if customer else ''),
        customer_name=customer.full_name if customer else '',
        charger_id=session.charger_id,
        station_id=session.station_id,
        energy_kwh=bill['energy_kwh'],
        duration_minutes=bill['duration_minutes'],
        idle_minutes=bill['idle_minutes'],
        energy_charge_inr=bill['energy_charge_inr'],
        time_charge_inr=bill['time_charge_inr'],
        session_fee_inr=bill['session_fee_inr'],
        idle_fee_inr=bill['idle_fee_inr'],
        subtotal_inr=bill['subtotal_inr'],
        gst_percent=bill['gst_percent'],
        cgst_inr=bill['cgst_inr'],
        sgst_inr=bill['sgst_inr'],
        tax_inr=bill['tax_inr'],
        total_inr=bill['total_inr'],
        status='Issued',
        issued_at=utc_now_iso(),
    )
    db.add(inv)
    if bill['total_inr'] > 0 and (session.amount_inr or 0) == 0:
        session.amount_inr = bill['total_inr']
    await db.commit()
    await db.refresh(inv)
    return inv


def invoice_to_dict(inv: InvoiceRecord) -> dict[str, Any]:
    return {
        'id': inv.id,
        'invoice_no': inv.invoice_no,
        'session_id': inv.session_id,
        'order_id': inv.order_id,
        'customer_id': inv.customer_id,
        'customer_mobile': inv.customer_mobile,
        'customer_name': inv.customer_name,
        'charger_id': inv.charger_id,
        'station_id': inv.station_id,
        'energy_kwh': inv.energy_kwh,
        'duration_minutes': inv.duration_minutes,
        'idle_minutes': inv.idle_minutes,
        'energy_charge_inr': inv.energy_charge_inr,
        'time_charge_inr': inv.time_charge_inr,
        'session_fee_inr': inv.session_fee_inr,
        'idle_fee_inr': inv.idle_fee_inr,
        'subtotal_inr': inv.subtotal_inr,
        'gst_percent': inv.gst_percent,
        'cgst_inr': inv.cgst_inr,
        'sgst_inr': inv.sgst_inr,
        'tax_inr': inv.tax_inr,
        'total_inr': inv.total_inr,
        'status': inv.status,
        'issued_at': inv.issued_at,
    }

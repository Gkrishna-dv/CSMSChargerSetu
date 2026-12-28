"""CPO / Partner registration, verification, station ownership, commission, revenue sharing & settlements."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_admin, require_permission
from ...models import BankKYC, Charger, ChargingSession, Partner, PartnerSettlement, Station, WhatsAppAlertNumber
from ...models.auth import UserAccount
from ...ocpp.protocol import utc_now_iso
from ...schemas import PartnerCreate

router = APIRouter(prefix='/partners', tags=['partners'])
password_hasher = PasswordHash.recommended()


def _r2(val: float | Decimal) -> float:
    return float(Decimal(str(val or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


class PartnerUpdate(BaseModel):
    organisation_name: str | None = Field(default=None, min_length=2, max_length=180)
    mobile: str | None = None
    revenue_share: float | None = Field(default=None, ge=0, le=100)
    commission_percent: float | None = Field(default=None, ge=0, le=100)
    is_cpo: bool | None = None


class PartnerVerifyRequest(BaseModel):
    status: str = Field(pattern='^(Verified|Rejected|Pending)$')


class SettlementCreateRequest(BaseModel):
    period_start: str = ''
    period_end: str = ''


class SettlementPayRequest(BaseModel):
    payout_reference: str = Field(min_length=2, max_length=120)


def _partner_dict(p: Partner, station_count: int = 0) -> dict:
    return {
        'id': p.id,
        'organisation_name': p.organisation_name,
        'email': p.email,
        'mobile': p.mobile,
        'type': p.partner_type,
        'is_cpo': bool(p.is_cpo),
        'revenue_share': p.revenue_share,
        'commission_percent': p.commission_percent,
        'verification_status': p.verification_status,
        'status': p.verification_status,
        'verified_by': p.verified_by,
        'verified_at': p.verified_at,
        'stations_count': station_count,
        'created_at': p.created_at,
    }


@router.get('')
async def list_partners(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'analytics.read')),
):
    rows = (await db.scalars(select(Partner).order_by(Partner.id.desc()))).all()
    out = []
    for p in rows:
        stations = (await db.scalars(select(Station.id).where(Station.partner_id == p.id))).all()
        out.append(_partner_dict(p, len(stations)))
    return out


@router.post('', status_code=201)
async def create_partner(
    payload: PartnerCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage')),
):
    existing = await db.scalar(select(Partner).where(Partner.email == payload.email))
    if existing:
        raise HTTPException(409, 'A partner with this email already exists.')
    temp_password = secrets.token_urlsafe(12)
    partner = Partner(
        organisation_name=payload.organisation_name.strip(),
        email=payload.email.strip().lower(),
        mobile=payload.mobile.strip(),
        partner_type=payload.partner_type,
        revenue_share=payload.revenue_share,
        commission_percent=round(max(0.0, 100.0 - payload.revenue_share), 2),
        verification_status='Pending',
        is_cpo=True,
        password=password_hasher.hash(temp_password),
        created_at=utc_now_iso(),
    )
    db.add(partner)
    await db.flush()
    for phone in payload.whatsapp_numbers:
        db.add(WhatsAppAlertNumber(partner_id=partner.id, phone=phone))
    if any((payload.beneficiary_name, payload.account_number, payload.ifsc, payload.pan, payload.gstin)):
        db.add(
            BankKYC(
                partner_id=partner.id,
                beneficiary_name=payload.beneficiary_name,
                account_number=payload.account_number,
                ifsc=payload.ifsc,
                pan=payload.pan,
                gstin=payload.gstin,
            )
        )
    await db.commit()
    await db.refresh(partner)
    return _partner_dict(partner, 0)


@router.put('/{partner_id}')
async def update_partner(
    partner_id: int,
    payload: PartnerUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage')),
):
    partner = await db.get(Partner, partner_id)
    if not partner:
        raise HTTPException(404, 'Partner not found')
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(partner, k, v)
    await db.commit()
    await db.refresh(partner)
    return _partner_dict(partner)


@router.post('/{partner_id}/verify')
async def verify_partner(
    partner_id: int,
    payload: PartnerVerifyRequest,
    db: AsyncSession = Depends(get_db),
    admin: UserAccount = Depends(require_admin),
):
    partner = await db.get(Partner, partner_id)
    if not partner:
        raise HTTPException(404, 'Partner not found')
    partner.verification_status = payload.status
    partner.verified_by = admin.username
    partner.verified_at = utc_now_iso()
    await db.commit()
    await db.refresh(partner)
    return _partner_dict(partner)


@router.post('/{partner_id}/stations/{station_id}')
async def assign_station_ownership(
    partner_id: int,
    station_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'stations.manage')),
):
    partner = await db.get(Partner, partner_id)
    if not partner:
        raise HTTPException(404, 'Partner not found')
    station = await db.get(Station, station_id)
    if not station:
        raise HTTPException(404, 'Station not found')
    station.partner_id = partner.id
    station.updated_at = utc_now_iso()
    await db.commit()
    return {'partner_id': partner.id, 'station_id': station.id, 'station_name': station.name}


@router.get('/{partner_id}/report')
async def partner_report(
    partner_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'analytics.read')),
):
    partner = await db.get(Partner, partner_id)
    if not partner:
        raise HTTPException(404, 'Partner not found')
    stations = (await db.scalars(select(Station).where(Station.partner_id == partner.id))).all()
    station_ids = [s.id for s in stations]
    chargers = (await db.scalars(select(Charger).where(Charger.station_id.in_(station_ids)))).all() if station_ids else []
    sessions = (await db.scalars(select(ChargingSession).where(ChargingSession.station_id.in_(station_ids)))).all() if station_ids else []
    settlements = (await db.scalars(select(PartnerSettlement).where(PartnerSettlement.partner_id == partner.id).order_by(PartnerSettlement.id.desc()))).all()

    gross = _r2(sum(float(s.amount_inr or 0) for s in sessions))
    energy = round(sum(float(s.energy_kwh or 0) for s in sessions), 3)
    share_pct = Decimal(str(partner.revenue_share or 0))
    partner_share = _r2(Decimal(str(gross)) * share_pct / Decimal('100'))
    platform_fee = _r2(Decimal(str(gross)) - Decimal(str(partner_share)))

    return {
        'partner': _partner_dict(partner, len(stations)),
        'stations': [{'id': s.id, 'name': s.name, 'city': s.city, 'status': s.status} for s in stations],
        'chargers_count': len(chargers),
        'online_chargers': sum(1 for c in chargers if c.is_online),
        'sessions_count': len(sessions),
        'energy_kwh': energy,
        'gross_revenue_inr': gross,
        'revenue_share_percent': partner.revenue_share,
        'partner_share_inr': partner_share,
        'platform_fee_inr': platform_fee,
        'settlements': [
            {
                'id': st.id,
                'settlement_ref': st.settlement_ref,
                'sessions_count': st.sessions_count,
                'gross_revenue_inr': st.gross_revenue_inr,
                'partner_share_inr': st.partner_share_inr,
                'platform_fee_inr': st.platform_fee_inr,
                'status': st.status,
                'payout_reference': st.payout_reference,
                'created_at': st.created_at,
                'paid_at': st.paid_at,
            }
            for st in settlements
        ],
    }


@router.get('/settlements')
async def list_all_settlements(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'analytics.read')),
):
    rows = (await db.scalars(select(PartnerSettlement).order_by(PartnerSettlement.id.desc()).limit(200))).all()
    out = []
    for st in rows:
        p = await db.get(Partner, st.partner_id)
        out.append({
            'id': st.id,
            'settlement_ref': st.settlement_ref,
            'partner_id': st.partner_id,
            'partner_name': p.organisation_name if p else '—',
            'period_start': st.period_start,
            'period_end': st.period_end,
            'sessions_count': st.sessions_count,
            'gross_revenue_inr': st.gross_revenue_inr,
            'commission_percent': st.commission_percent,
            'partner_share_inr': st.partner_share_inr,
            'platform_fee_inr': st.platform_fee_inr,
            'status': st.status,
            'payout_reference': st.payout_reference,
            'created_at': st.created_at,
            'paid_at': st.paid_at,
        })
    return out


@router.post('/{partner_id}/settlements', status_code=201)
async def create_partner_settlement(
    partner_id: int,
    payload: SettlementCreateRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    partner = await db.get(Partner, partner_id)
    if not partner:
        raise HTTPException(404, 'Partner not found')
    if partner.verification_status != 'Verified':
        raise HTTPException(409, 'Partner must be Verified before creating a settlement.')

    station_ids = (await db.scalars(select(Station.id).where(Station.partner_id == partner.id))).all()
    q = select(ChargingSession).where(ChargingSession.station_id.in_(station_ids)) if station_ids else None
    sessions = (await db.scalars(q)).all() if q is not None else []
    if payload.period_start:
        sessions = [s for s in sessions if (s.started_at or '') >= payload.period_start]
    if payload.period_end:
        sessions = [s for s in sessions if (s.started_at or '') <= payload.period_end]

    gross = _r2(sum(float(s.amount_inr or 0) for s in sessions))
    share_pct = Decimal(str(partner.revenue_share or 0))
    partner_share = _r2(Decimal(str(gross)) * share_pct / Decimal('100'))
    platform_fee = _r2(Decimal(str(gross)) - Decimal(str(partner_share)))

    settlement = PartnerSettlement(
        settlement_ref=f'SET-{partner.id}-{secrets.token_hex(3).upper()}',
        partner_id=partner.id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        sessions_count=len(sessions),
        gross_revenue_inr=gross,
        commission_percent=round(100.0 - float(partner.revenue_share or 0), 2),
        partner_share_inr=partner_share,
        platform_fee_inr=platform_fee,
        status='Pending',
        created_at=utc_now_iso(),
    )
    db.add(settlement)
    await db.commit()
    await db.refresh(settlement)
    return {
        'id': settlement.id,
        'settlement_ref': settlement.settlement_ref,
        'partner_id': partner.id,
        'sessions_count': settlement.sessions_count,
        'gross_revenue_inr': settlement.gross_revenue_inr,
        'partner_share_inr': settlement.partner_share_inr,
        'platform_fee_inr': settlement.platform_fee_inr,
        'status': settlement.status,
    }


@router.post('/settlements/{settlement_id}/pay')
async def mark_settlement_paid(
    settlement_id: int,
    payload: SettlementPayRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    settlement = await db.get(PartnerSettlement, settlement_id)
    if not settlement:
        raise HTTPException(404, 'Settlement not found')
    settlement.status = 'Paid'
    settlement.payout_reference = payload.payout_reference.strip()
    settlement.paid_at = utc_now_iso()
    await db.commit()
    return {'id': settlement.id, 'settlement_ref': settlement.settlement_ref, 'status': 'Paid', 'payout_reference': settlement.payout_reference}

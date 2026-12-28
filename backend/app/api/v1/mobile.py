"""Secure Customer Mobile API adapter (/api/v1/mobile/*) with Argon2 + Bearer token auth."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import math
import re
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...models import (
    Charger,
    ChargingSession,
    Connector,
    CustomerAuthToken,
    CustomerProfile,
    DriverWallet,
    InvoiceRecord,
    PaymentOrder,
    RfidUser,
    Station,
    WalletTransaction,
)
from ...ocpp.manager import manager
from ...ocpp.protocol import parse_iso_utc, utc_now_iso
from ...services.billing_service import invoice_to_dict, resolve_tariff_for_charger
from ...services.payment_gateway import create_gateway_order
from ...services.session_service import session_to_dict
from .public import _activate_paid_order, clean_mobile, payment_order_id
from .wallets import apply_wallet_movement, get_or_create_wallet_for_mobile

mobile_router = APIRouter(prefix='/mobile', tags=['mobile customer app'])
password_hasher = PasswordHash.recommended()
DUMMY_HASH = password_hasher.hash('not-a-real-mobile-password')


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(min(1.0, a))), 2)


class MobileRegister(BaseModel):
    full_name: str = Field(min_length=2, max_length=140)
    mobile: str = Field(min_length=7, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    email: str = Field(default='', max_length=180)
    vehicle_make: str = Field(default='', max_length=80)
    vehicle_model: str = Field(default='', max_length=100)


class MobileLogin(BaseModel):
    mobile: str = Field(min_length=7, max_length=32)
    password: str = Field(min_length=8, max_length=128)


class MobileProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=140)
    email: str | None = Field(default=None, max_length=180)
    vehicle_make: str | None = Field(default=None, max_length=80)
    vehicle_model: str | None = Field(default=None, max_length=100)


class MobileSessionStart(BaseModel):
    charger_id: str = Field(min_length=1, max_length=100)
    connector_no: int = Field(default=1, ge=1, le=20)
    billing_mode: str = Field(default='amount', pattern='^(amount|time)$')
    value: float = Field(gt=0, le=100000)
    payment_method: str = Field(
        default='Wallet',
        pattern='^(Wallet|UPI|Google Pay|PhonePe|Paytm|Paytm UPI|BHIM|Amazon Pay UPI|CRED UPI|Debit Card|Credit Card|Card|Net Banking)$',
    )


async def require_customer(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> CustomerProfile:
    if not authorization or not authorization.lower().startswith('bearer '):
        raise HTTPException(401, 'Customer Bearer token required.')
    raw = authorization.split(' ', 1)[1].strip()
    tok = await db.get(CustomerAuthToken, _hash_token(raw))
    if not tok:
        raise HTTPException(401, 'Invalid or expired customer token.')
    exp = parse_iso_utc(tok.expires_at)
    if exp is not None and exp <= datetime.now(timezone.utc):
        await db.delete(tok)
        await db.commit()
        raise HTTPException(401, 'Customer session expired.')
    cust = await db.get(CustomerProfile, tok.customer_id)
    if not cust or cust.status != 'Active':
        raise HTTPException(401, 'Customer account is inactive.')
    return cust


async def _issue_token(db: AsyncSession, customer: CustomerProfile) -> str:
    raw = f'csm_{secrets.token_urlsafe(32)}'
    now = datetime.now(timezone.utc)
    db.add(
        CustomerAuthToken(
            token_hash=_hash_token(raw),
            customer_id=customer.id,
            expires_at=(now + timedelta(days=7)).isoformat().replace('+00:00', 'Z'),
            created_at=now.isoformat().replace('+00:00', 'Z'),
        )
    )
    await db.flush()
    return raw


@mobile_router.post('/auth/register', status_code=201)
async def mobile_register(payload: MobileRegister, db: AsyncSession = Depends(get_db)):
    mobile = clean_mobile(payload.mobile)
    if len(re.sub(r'[^0-9]', '', mobile)) < 7:
        raise HTTPException(422, 'Enter a valid mobile number.')
    existing = await db.scalar(select(CustomerProfile).where(CustomerProfile.mobile == mobile))
    if existing and existing.password_hash:
        raise HTTPException(409, 'Mobile number is already registered.')
    now = utc_now_iso()
    if existing is None:
        cust = CustomerProfile(
            full_name=payload.full_name.strip(),
            mobile=mobile,
            email=payload.email.strip(),
            password_hash=password_hasher.hash(payload.password),
            vehicle_make=payload.vehicle_make.strip(),
            vehicle_model=payload.vehicle_model.strip(),
            status='Active',
            created_at=now,
            updated_at=now,
        )
        db.add(cust)
        await db.flush()
    else:
        cust = existing
        cust.full_name = payload.full_name.strip()
        cust.email = payload.email.strip() or cust.email
        cust.password_hash = password_hasher.hash(payload.password)
        cust.vehicle_make = payload.vehicle_make.strip() or cust.vehicle_make
        cust.vehicle_model = payload.vehicle_model.strip() or cust.vehicle_model
        cust.updated_at = now

    await get_or_create_wallet_for_mobile(db, mobile=mobile, driver_name=cust.full_name, customer_id=cust.id)
    token = await _issue_token(db, cust)
    await db.commit()
    return {
        'access_token': token,
        'token_type': 'bearer',
        'customer': {'id': cust.id, 'full_name': cust.full_name, 'mobile': cust.mobile, 'email': cust.email, 'vehicle_make': cust.vehicle_make, 'vehicle_model': cust.vehicle_model},
    }


@mobile_router.post('/auth/login')
async def mobile_login(payload: MobileLogin, db: AsyncSession = Depends(get_db)):
    mobile = clean_mobile(payload.mobile)
    cust = await db.scalar(select(CustomerProfile).where(CustomerProfile.mobile == mobile))
    valid = password_hasher.verify(payload.password, cust.password_hash if (cust and cust.password_hash) else DUMMY_HASH)
    if not cust or not valid or cust.status != 'Active':
        raise HTTPException(401, 'Invalid mobile number or password.')
    token = await _issue_token(db, cust)
    await db.commit()
    return {
        'access_token': token,
        'token_type': 'bearer',
        'customer': {'id': cust.id, 'full_name': cust.full_name, 'mobile': cust.mobile, 'email': cust.email, 'vehicle_make': cust.vehicle_make, 'vehicle_model': cust.vehicle_model},
    }


@mobile_router.post('/auth/logout', status_code=204)
async def mobile_logout(authorization: str | None = Header(default=None), db: AsyncSession = Depends(get_db)):
    if authorization and authorization.lower().startswith('bearer '):
        raw = authorization.split(' ', 1)[1].strip()
        tok = await db.get(CustomerAuthToken, _hash_token(raw))
        if tok:
            await db.delete(tok)
            await db.commit()


@mobile_router.get('/profile')
async def mobile_profile(customer: CustomerProfile = Depends(require_customer), db: AsyncSession = Depends(get_db)):
    wallet = await get_or_create_wallet_for_mobile(db, mobile=customer.mobile, driver_name=customer.full_name, customer_id=customer.id)
    rfids = (await db.scalars(select(RfidUser).where(RfidUser.customer_id == customer.id))).all()
    await db.commit()
    return {
        'id': customer.id,
        'full_name': customer.full_name,
        'mobile': customer.mobile,
        'email': customer.email,
        'vehicle_make': customer.vehicle_make,
        'vehicle_model': customer.vehicle_model,
        'wallet_balance': round(float(wallet.balance or 0), 2),
        'rfid_tags': [{'tag': r.tag, 'status': r.status} for r in rfids],
    }


@mobile_router.put('/profile')
async def mobile_update_profile(
    payload: MobileProfileUpdate,
    customer: CustomerProfile = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(customer, k, v.strip() if isinstance(v, str) else v)
    customer.updated_at = utc_now_iso()
    await db.commit()
    return {'id': customer.id, 'full_name': customer.full_name, 'email': customer.email, 'vehicle_make': customer.vehicle_make, 'vehicle_model': customer.vehicle_model}


@mobile_router.get('/stations/nearby')
async def nearby_stations(
    lat: float | None = Query(default=None),
    lng: float | None = Query(default=None),
    radius_km: float = Query(default=100.0, gt=0, le=5000),
    db: AsyncSession = Depends(get_db),
):
    stations = (await db.scalars(select(Station).where(Station.status == 'Active'))).all()
    out = []
    for s in stations:
        dist = _haversine_km(lat, lng, s.latitude, s.longitude) if (lat is not None and lng is not None and (s.latitude or s.longitude)) else None
        if dist is not None and dist > radius_km:
            continue
        chargers = (await db.scalars(select(Charger).where(Charger.station_id == s.id))).all()
        charger_ids = [c.charger_id for c in chargers]
        conns = (await db.scalars(select(Connector).where(Connector.charger_id.in_(charger_ids)))).all() if charger_ids else []
        available = sum(1 for cn in conns if cn.status == 'Available')
        out.append({
            'id': s.id,
            'name': s.name,
            'address': s.address,
            'city': s.city,
            'latitude': s.latitude,
            'longitude': s.longitude,
            'distance_km': dist,
            'chargers_count': len(chargers),
            'available_connectors': available,
            'total_connectors': len(conns),
            'max_power_kw': max([float(c.power_kw or 0) for c in chargers], default=0.0),
            'chargers': [
                {'charger_id': c.charger_id, 'status': c.status, 'power_kw': c.power_kw, 'power_type': c.power_type, 'is_online': c.charger_id in manager.chargers or bool(c.is_online)}
                for c in chargers
            ],
        })
    out.sort(key=lambda x: x['distance_km'] if x['distance_km'] is not None else 99999)
    return out


@mobile_router.get('/chargers/{charger_id}')
async def mobile_charger_scan(charger_id: str, db: AsyncSession = Depends(get_db)):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    station = await db.get(Station, charger.station_id)
    tariff = await resolve_tariff_for_charger(db, charger)
    conns = (await db.scalars(select(Connector).where(Connector.charger_id == charger_id).order_by(Connector.connector_no))).all()
    return {
        'charger_id': charger.charger_id,
        'station_name': station.name if station else '',
        'status': charger.status,
        'is_online': charger.charger_id in manager.chargers or bool(charger.is_online),
        'power_kw': charger.power_kw,
        'power_type': charger.power_type,
        'tariff': {'name': tariff.name, 'selling_price': tariff.selling_price, 'per_minute_rate': tariff.per_minute_rate, 'session_fee': tariff.session_fee} if tariff else None,
        'connectors': [{'connector_no': c.connector_no, 'status': c.status, 'connector_type': c.connector_type, 'max_power_kw': c.max_power_kw} for c in conns],
    }


@mobile_router.get('/wallet')
async def mobile_wallet(customer: CustomerProfile = Depends(require_customer), db: AsyncSession = Depends(get_db)):
    wallet = await get_or_create_wallet_for_mobile(db, mobile=customer.mobile, driver_name=customer.full_name, customer_id=customer.id)
    txs = (await db.scalars(select(WalletTransaction).where(WalletTransaction.wallet_id == wallet.id).order_by(WalletTransaction.id.desc()).limit(50))).all()
    await db.commit()
    return {
        'wallet_id': wallet.id,
        'balance': round(float(wallet.balance or 0), 2),
        'added_total': round(float(wallet.added_total or 0), 2),
        'spent_total': round(float(wallet.spent_total or 0), 2),
        'refunded_total': round(float(wallet.refunded_total or 0), 2),
        'transactions': [
            {'id': t.id, 'type': t.transaction_type, 'amount': t.amount, 'balance_after': t.balance_after, 'reference': t.reference, 'note': t.note, 'created_at': t.created_at}
            for t in txs
        ],
    }


@mobile_router.post('/sessions/start', status_code=201)
async def mobile_start_session(
    payload: MobileSessionStart,
    request: Request,
    customer: CustomerProfile = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == payload.charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    amount = round(payload.value if payload.billing_mode == 'amount' else max(10.0, payload.value * 2.0), 2)
    oid = payment_order_id()
    gw = await create_gateway_order(oid, amount, customer.mobile, payload.payment_method, base_url=str(request.base_url).rstrip('/'))
    payment = PaymentOrder(
        order_id=oid,
        charger_id=charger.charger_id,
        connector_no=payload.connector_no,
        customer_id=customer.id,
        mobile=customer.mobile,
        billing_mode=payload.billing_mode,
        requested_value=payload.value,
        amount_inr=amount,
        duration_minutes=int(payload.value) if payload.billing_mode == 'time' else 0,
        payment_method=payload.payment_method,
        payment_status='Created',
        gateway_provider=gw['gateway_provider'],
        gateway_mode=gw['gateway_mode'],
        gateway_order_id=gw['gateway_order_id'],
        payment_link_url=gw['payment_link_url'],
        session_access_token=secrets.token_hex(16),
        created_at=utc_now_iso(),
    )
    db.add(payment)
    await db.flush()

    if payload.payment_method == 'Wallet':
        wallet = await get_or_create_wallet_for_mobile(db, mobile=customer.mobile, driver_name=customer.full_name, customer_id=customer.id)
        tx = await apply_wallet_movement(db, wallet, 'debit', amount, reference=oid, note=f'Mobile session on {charger.charger_id}')
        return await _activate_paid_order(
            db,
            payment,
            charger,
            verified_via='wallet_debit',
            gateway_payment_id=f'WALLET_TX_{tx.id}',
            connector_no=payload.connector_no,
        )

    await db.commit()
    return {
        'order_id': payment.order_id,
        'gateway_order_id': payment.gateway_order_id,
        'payment_link_url': payment.payment_link_url,
        'payment_status': 'Created',
        'amount_inr': payment.amount_inr,
        'message': 'Complete verified gateway payment to start charging.',
    }


@mobile_router.post('/sessions/{session_id}/stop')
async def mobile_stop_session(
    session_id: str,
    customer: CustomerProfile = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id, ChargingSession.mobile == customer.mobile))
    if not session:
        raise HTTPException(404, 'Session not found for this customer.')
    if session.ocpp_transaction_id is None:
        raise HTTPException(409, 'Charger has not confirmed StartTransaction yet.')
    res = await manager.send_command(
        session.charger_id,
        'RemoteStopTransaction',
        {'transactionId': int(session.ocpp_transaction_id)},
        initiated_by=f'mobile:{customer.mobile}',
    )
    await db.refresh(session)
    return {'session_id': session.transaction_id, 'session_status': session.status, 'confirmed': bool(res.get('confirmed')), 'ocpp': res}


@mobile_router.get('/sessions')
async def mobile_sessions_history(customer: CustomerProfile = Depends(require_customer), db: AsyncSession = Depends(get_db)):
    sessions = (await db.scalars(select(ChargingSession).where(ChargingSession.mobile == customer.mobile).order_by(ChargingSession.id.desc()).limit(100))).all()
    invoices = (await db.scalars(select(InvoiceRecord).where((InvoiceRecord.customer_id == customer.id) | (InvoiceRecord.customer_mobile == customer.mobile)).order_by(InvoiceRecord.id.desc()).limit(100))).all()
    return {'sessions': [session_to_dict(s) for s in sessions], 'invoices': [invoice_to_dict(i) for i in invoices]}

"""Customer profiles, RFID association, and charging/payment/invoice history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import ChargingSession, CustomerProfile, DriverWallet, InvoiceRecord, PaymentOrder, RfidUser
from ...ocpp.protocol import utc_now_iso
from ...services.billing_service import invoice_to_dict
from ...services.session_service import session_to_dict
from .wallets import get_or_create_wallet_for_mobile

router = APIRouter(prefix='/customers', tags=['customers'])


class CustomerCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=140)
    mobile: str = Field(min_length=7, max_length=32)
    email: str = Field(default='', max_length=180)
    vehicle_make: str = Field(default='', max_length=80)
    vehicle_model: str = Field(default='', max_length=100)


class CustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=140)
    email: str | None = Field(default=None, max_length=180)
    vehicle_make: str | None = Field(default=None, max_length=80)
    vehicle_model: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, pattern='^(Active|Suspended)$')


class CustomerRfidLink(BaseModel):
    tag: str = Field(min_length=1, max_length=20)
    user_type: str = 'Individual'


def _cust_dict(c: CustomerProfile, wallet: DriverWallet | None = None, rfid_tags: list[str] | None = None, sessions_count: int = 0) -> dict:
    return {
        'id': c.id,
        'full_name': c.full_name,
        'mobile': c.mobile,
        'email': c.email,
        'vehicle_make': c.vehicle_make,
        'vehicle_model': c.vehicle_model,
        'status': c.status,
        'wallet_balance': round(float(wallet.balance or 0), 2) if wallet else 0.0,
        'rfid_tags': rfid_tags or [],
        'sessions_count': sessions_count,
        'created_at': c.created_at,
        'updated_at': c.updated_at,
    }


@router.get('')
async def list_customers(
    search: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'wallets.read')),
):
    q = select(CustomerProfile).order_by(CustomerProfile.id.desc())
    if search:
        like = f'%{search.strip()}%'
        q = q.where((CustomerProfile.full_name.ilike(like)) | (CustomerProfile.mobile.ilike(like)) | (CustomerProfile.email.ilike(like)))
    rows = (await db.scalars(q.limit(300))).all()
    out = []
    for c in rows:
        wallet = await db.scalar(select(DriverWallet).where((DriverWallet.customer_id == c.id) | (DriverWallet.mobile == c.mobile)))
        rfids = (await db.scalars(select(RfidUser).where(RfidUser.customer_id == c.id))).all()
        s_count = await db.scalar(select(func.count()).select_from(ChargingSession).where(ChargingSession.mobile == c.mobile)) or 0
        out.append(_cust_dict(c, wallet, [r.tag for r in rfids], int(s_count)))
    return out


@router.post('', status_code=201)
async def create_customer(
    payload: CustomerCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'settings.manage')),
):
    mobile = payload.mobile.strip()
    if await db.scalar(select(CustomerProfile).where(CustomerProfile.mobile == mobile)):
        raise HTTPException(409, 'A customer with this mobile number already exists.')
    now = utc_now_iso()
    cust = CustomerProfile(
        full_name=payload.full_name.strip(),
        mobile=mobile,
        email=payload.email.strip(),
        vehicle_make=payload.vehicle_make.strip(),
        vehicle_model=payload.vehicle_model.strip(),
        status='Active',
        created_at=now,
        updated_at=now,
    )
    db.add(cust)
    await db.flush()
    wallet = await get_or_create_wallet_for_mobile(db, mobile=mobile, driver_name=cust.full_name, customer_id=cust.id)
    await db.commit()
    await db.refresh(cust)
    return _cust_dict(cust, wallet, [], 0)


@router.put('/{customer_id}')
async def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'settings.manage')),
):
    cust = await db.get(CustomerProfile, customer_id)
    if not cust:
        raise HTTPException(404, 'Customer not found')
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(cust, k, v.strip() if isinstance(v, str) else v)
    cust.updated_at = utc_now_iso()
    await db.commit()
    await db.refresh(cust)
    return _cust_dict(cust)


@router.post('/{customer_id}/rfid', status_code=201)
async def associate_customer_rfid(
    customer_id: int,
    payload: CustomerRfidLink,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    cust = await db.get(CustomerProfile, customer_id)
    if not cust:
        raise HTTPException(404, 'Customer not found')
    tag = payload.tag.strip()
    rfid = await db.scalar(select(RfidUser).where(func.lower(RfidUser.tag) == tag.lower()))
    now = utc_now_iso()
    if rfid is None:
        rfid = RfidUser(
            customer_id=cust.id,
            name=cust.full_name,
            tag=tag,
            customer_ref=f'CUST-{cust.id}',
            user_type=payload.user_type,
            phone=cust.mobile,
            email=cust.email,
            status='Active',
            created_at=now,
            updated_at=now,
        )
        db.add(rfid)
    else:
        rfid.customer_id = cust.id
        rfid.name = cust.full_name
        rfid.phone = cust.mobile
        rfid.customer_ref = f'CUST-{cust.id}'
        rfid.updated_at = now
    await db.commit()
    await db.refresh(rfid)
    return {'rfid_id': rfid.id, 'tag': rfid.tag, 'customer_id': cust.id, 'status': rfid.status}


@router.get('/{customer_id}/history')
async def customer_history(
    customer_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'wallets.read')),
):
    cust = await db.get(CustomerProfile, customer_id)
    if not cust:
        raise HTTPException(404, 'Customer not found')
    rfids = (await db.scalars(select(RfidUser).where(RfidUser.customer_id == cust.id))).all()
    rfid_ids = [r.id for r in rfids]
    q_sess = select(ChargingSession).where(
        (ChargingSession.mobile == cust.mobile) | (ChargingSession.rfid_user_id.in_(rfid_ids) if rfid_ids else False)
    ).order_by(ChargingSession.id.desc()).limit(200)
    sessions = (await db.scalars(q_sess)).all()
    orders = (
        await db.scalars(
            select(PaymentOrder)
            .where((PaymentOrder.customer_id == cust.id) | (PaymentOrder.mobile == cust.mobile))
            .order_by(PaymentOrder.id.desc())
            .limit(200)
        )
    ).all()
    invoices = (
        await db.scalars(
            select(InvoiceRecord)
            .where((InvoiceRecord.customer_id == cust.id) | (InvoiceRecord.customer_mobile == cust.mobile))
            .order_by(InvoiceRecord.id.desc())
            .limit(200)
        )
    ).all()
    wallet = await db.scalar(select(DriverWallet).where((DriverWallet.customer_id == cust.id) | (DriverWallet.mobile == cust.mobile)))

    return {
        'customer': _cust_dict(cust, wallet, [r.tag for r in rfids], len(sessions)),
        'sessions': [session_to_dict(s) for s in sessions],
        'payments': [
            {'order_id': o.order_id, 'amount_inr': o.amount_inr, 'payment_method': o.payment_method, 'payment_status': o.payment_status, 'created_at': o.created_at}
            for o in orders
        ],
        'invoices': [invoice_to_dict(i) for i in invoices],
    }

"""Admin payment orders, refunds, reconciliation, and gateway configuration endpoints."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from secrets import token_hex

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_admin, require_permission
from ...models import DriverWallet, PaymentOrder, PaymentRefund
from ...models.auth import UserAccount
from ...ocpp.protocol import utc_now_iso
from ...services.payment_gateway import gateway_status, issue_gateway_refund
from .wallets import apply_wallet_movement, get_or_create_wallet_for_mobile

router = APIRouter(prefix='/payments', tags=['payments'])


def _r2(val: float) -> float:
    return float(Decimal(str(val)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


class RefundRequest(BaseModel):
    amount_inr: float = Field(gt=0)
    reason: str = Field(default='Customer refund', max_length=240)
    destination: str = Field(default='gateway', pattern='^(gateway|wallet)$')


def _order_dict(o: PaymentOrder) -> dict:
    return {
        'id': o.id,
        'order_id': o.order_id,
        'charger_id': o.charger_id,
        'connector_no': o.connector_no,
        'customer_id': o.customer_id,
        'mobile': o.mobile,
        'billing_mode': o.billing_mode,
        'requested_value': o.requested_value,
        'amount_inr': round(float(o.amount_inr or 0), 2),
        'refunded_amount_inr': round(float(o.refunded_amount_inr or 0), 2),
        'duration_minutes': o.duration_minutes,
        'payment_method': o.payment_method,
        'payment_status': o.payment_status,
        'gateway_provider': o.gateway_provider,
        'gateway_mode': o.gateway_mode,
        'gateway_order_id': o.gateway_order_id,
        'gateway_payment_id': o.gateway_payment_id,
        'verified_via': o.verified_via,
        'reconciled': bool(o.reconciled),
        'roaming': bool(o.roaming),
        'roaming_partner': o.roaming_partner,
        'payment_network': o.payment_network,
        'session_id': o.session_id,
        'created_at': o.created_at,
        'verified_at': o.verified_at,
    }


@router.get('/config')
async def get_payment_gateway_config(
    _=Depends(require_permission('analytics.read', 'sessions.read', 'settings.manage')),
):
    return gateway_status()


@router.get('/orders')
async def list_payment_orders(
    status: str | None = None,
    method: str | None = None,
    mode: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'wallets.read')),
):
    q = select(PaymentOrder).order_by(PaymentOrder.id.desc()).limit(limit)
    if status:
        q = q.where(PaymentOrder.payment_status == status)
    if method:
        q = q.where(PaymentOrder.payment_method == method)
    if mode:
        q = q.where(PaymentOrder.gateway_mode == mode)
    rows = (await db.scalars(q)).all()
    return [_order_dict(o) for o in rows]


@router.get('/refunds')
async def list_refunds(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'analytics.read', 'wallets.read')),
):
    rows = (await db.scalars(select(PaymentRefund).order_by(PaymentRefund.id.desc()).limit(200))).all()
    return [
        {
            'id': r.id,
            'refund_id': r.refund_id,
            'order_id': r.order_id,
            'amount_inr': r.amount_inr,
            'reason': r.reason,
            'destination': r.destination,
            'gateway_refund_id': r.gateway_refund_id,
            'status': r.status,
            'initiated_by': r.initiated_by,
            'created_at': r.created_at,
            'processed_at': r.processed_at,
        }
        for r in rows
    ]


@router.post('/orders/{order_id}/refund', status_code=201)
async def refund_payment_order(
    order_id: str,
    payload: RefundRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_admin),
):
    order = await db.scalar(select(PaymentOrder).where(PaymentOrder.order_id == order_id))
    if not order:
        raise HTTPException(404, 'Payment order not found')
    if order.payment_status not in {'Paid', 'PartiallyRefunded'}:
        raise HTTPException(409, f'Cannot refund an order in status {order.payment_status!r}.')

    refundable = _r2(float(order.amount_inr or 0) - float(order.refunded_amount_inr or 0))
    req_amt = _r2(payload.amount_inr)
    if req_amt > refundable:
        raise HTTPException(422, f'Refund amount ₹{req_amt:.2f} exceeds remaining refundable amount ₹{refundable:.2f}.')

    now = utc_now_iso()
    refund_id = f'RFND-{token_hex(4).upper()}'

    if payload.destination == 'wallet' or order.payment_method == 'Wallet':
        wallet = await get_or_create_wallet_for_mobile(db, mobile=order.mobile, customer_id=order.customer_id)
        await apply_wallet_movement(db, wallet, 'refund', req_amt, reference=refund_id, note=payload.reason)
        gw_status = 'Processed'
        gw_ref = f'WALLET_{wallet.id}'
    else:
        gw_res = await issue_gateway_refund(order.gateway_payment_id, req_amt, reason=payload.reason)
        gw_status = gw_res['status']
        gw_ref = gw_res.get('gateway_refund_id', '')

    refund = PaymentRefund(
        refund_id=refund_id,
        order_id=order.order_id,
        amount_inr=req_amt,
        reason=payload.reason,
        destination='wallet' if (payload.destination == 'wallet' or order.payment_method == 'Wallet') else 'gateway',
        gateway_refund_id=gw_ref,
        status=gw_status,
        initiated_by=user.username,
        created_at=now,
        processed_at=now if gw_status == 'Processed' else '',
    )
    db.add(refund)

    if gw_status == 'Processed':
        order.refunded_amount_inr = _r2(float(order.refunded_amount_inr or 0) + req_amt)
        order.payment_status = 'Refunded' if order.refunded_amount_inr >= _r2(order.amount_inr) else 'PartiallyRefunded'

    await db.commit()
    return {
        'refund_id': refund.refund_id,
        'order_id': order.order_id,
        'amount_inr': refund.amount_inr,
        'status': refund.status,
        'destination': refund.destination,
        'order_status': order.payment_status,
    }


@router.post('/orders/{order_id}/reconcile')
async def reconcile_order(
    order_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    order = await db.scalar(select(PaymentOrder).where(PaymentOrder.order_id == order_id))
    if not order:
        raise HTTPException(404, 'Payment order not found')
    if order.payment_status not in {'Paid', 'PartiallyRefunded', 'Refunded'}:
        raise HTTPException(409, 'Only verified Paid/Refunded orders can be reconciled.')
    order.reconciled = True
    await db.commit()
    return {'order_id': order.order_id, 'reconciled': True}


@router.get('/reconciliation')
async def reconciliation_summary(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'sessions.read', 'wallets.read')),
):
    orders = (await db.scalars(select(PaymentOrder))).all()
    by_method: dict[str, dict] = defaultdict(lambda: {'count': 0, 'gross_inr': 0.0, 'refunded_inr': 0.0, 'net_inr': 0.0})
    gross = 0.0
    refunded = 0.0
    reconciled_count = 0
    unreconciled_paid = 0
    unverified_count = 0

    for o in orders:
        if o.payment_status in {'Paid', 'PartiallyRefunded', 'Refunded'}:
            amt = float(o.amount_inr or 0)
            ref = float(o.refunded_amount_inr or 0)
            gross += amt
            refunded += ref
            m = by_method[o.payment_method or 'UPI']
            m['count'] += 1
            m['gross_inr'] = round(m['gross_inr'] + amt, 2)
            m['refunded_inr'] = round(m['refunded_inr'] + ref, 2)
            m['net_inr'] = round(m['gross_inr'] - m['refunded_inr'], 2)
            if o.reconciled:
                reconciled_count += 1
            else:
                unreconciled_paid += 1
        else:
            unverified_count += 1

    return {
        'total_orders': len(orders),
        'paid_orders': reconciled_count + unreconciled_paid,
        'unverified_orders': unverified_count,
        'reconciled_orders': reconciled_count,
        'unreconciled_paid_orders': unreconciled_paid,
        'gross_inr': round(gross, 2),
        'refunded_inr': round(refunded, 2),
        'net_inr': round(gross - refunded, 2),
        'by_method': dict(by_method),
        'gateway': gateway_status(),
    }

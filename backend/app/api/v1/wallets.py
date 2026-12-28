"""Wallet management, top-ups, debits, refunds, and ledger transactions."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import CustomerProfile, DriverWallet, WalletTransaction
from ...ocpp.protocol import utc_now_iso

router = APIRouter(prefix='/wallets', tags=['wallets'])


def _r2(val: float) -> float:
    return float(Decimal(str(val)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


class WalletCreate(BaseModel):
    driver_name: str = Field(min_length=1, max_length=140)
    mobile: str = Field(default='', max_length=32)
    company: str = Field(default='—', max_length=140)
    customer_id: int | None = None


class WalletAdjustRequest(BaseModel):
    amount: float = Field(gt=0, le=500000)
    reference: str = Field(default='', max_length=100)
    note: str = Field(default='', max_length=240)


async def get_or_create_wallet_for_mobile(
    db: AsyncSession,
    mobile: str,
    driver_name: str = '',
    customer_id: int | None = None,
) -> DriverWallet:
    cleaned = mobile.strip()
    wallet = None
    if customer_id is not None:
        wallet = await db.scalar(select(DriverWallet).where(DriverWallet.customer_id == customer_id))
    if wallet is None and cleaned:
        wallet = await db.scalar(select(DriverWallet).where(DriverWallet.mobile == cleaned))
    if wallet is None:
        wallet = DriverWallet(
            customer_id=customer_id,
            mobile=cleaned,
            driver_name=driver_name or cleaned or 'EV Driver',
            balance=0.0,
            added_total=0.0,
            spent_total=0.0,
            refunded_total=0.0,
            sessions_count=0,
            updated_at=utc_now_iso(),
        )
        db.add(wallet)
        await db.flush()
    return wallet


async def apply_wallet_movement(
    db: AsyncSession,
    wallet: DriverWallet,
    transaction_type: str,
    amount: float,
    reference: str = '',
    note: str = '',
) -> WalletTransaction:
    amt = _r2(amount)
    if amt <= 0:
        raise HTTPException(422, 'Wallet transaction amount must be positive.')
    now = utc_now_iso()
    if transaction_type == 'debit':
        if _r2(wallet.balance) < amt:
            raise HTTPException(402, f'Insufficient wallet balance (available ₹{wallet.balance:.2f}, required ₹{amt:.2f}).')
        wallet.balance = _r2(wallet.balance - amt)
        wallet.spent_total = _r2(wallet.spent_total + amt)
        wallet.sessions_count = int(wallet.sessions_count or 0) + 1
    elif transaction_type == 'credit':
        wallet.balance = _r2(wallet.balance + amt)
        wallet.added_total = _r2(wallet.added_total + amt)
    elif transaction_type == 'refund':
        wallet.balance = _r2(wallet.balance + amt)
        wallet.refunded_total = _r2(wallet.refunded_total + amt)
    else:
        raise HTTPException(422, f'Unsupported wallet transaction type: {transaction_type}')

    wallet.updated_at = now
    tx = WalletTransaction(
        wallet_id=wallet.id,
        transaction_type=transaction_type,
        amount=amt,
        balance_after=wallet.balance,
        reference=reference,
        note=note,
        created_at=now,
    )
    db.add(tx)
    await db.flush()
    return tx


def _wallet_dict(w: DriverWallet) -> dict:
    return {
        'id': w.id,
        'customer_id': w.customer_id,
        'mobile': w.mobile,
        'name': w.driver_name,
        'driver_name': w.driver_name,
        'company': w.company,
        'balance': round(float(w.balance or 0), 2),
        'added': round(float(w.added_total or 0), 2),
        'spent': round(float(w.spent_total or 0), 2),
        'refunded': round(float(w.refunded_total or 0), 2),
        'sessions': int(w.sessions_count or 0),
        'updated_at': w.updated_at,
    }


@router.get('')
async def list_wallets(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('wallets.read', 'analytics.read', 'sessions.read')),
):
    rows = (await db.scalars(select(DriverWallet).order_by(DriverWallet.id.desc()))).all()
    return [_wallet_dict(w) for w in rows]


@router.get('/summary')
async def wallet_summary(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('wallets.read', 'analytics.read')),
):
    rows = (await db.scalars(select(DriverWallet))).all()
    return {
        'held': round(sum(float(w.balance or 0) for w in rows), 2),
        'drivers': sum(1 for w in rows if float(w.balance or 0) > 0),
        'total_wallets': len(rows),
        'added': round(sum(float(w.added_total or 0) for w in rows), 2),
        'spent': round(sum(float(w.spent_total or 0) for w in rows), 2),
        'refunded': round(sum(float(w.refunded_total or 0) for w in rows), 2),
    }


@router.post('', status_code=201)
async def create_wallet(
    payload: WalletCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('wallets.read', 'settings.manage')),
):
    if payload.customer_id is not None and await db.get(CustomerProfile, payload.customer_id) is None:
        raise HTTPException(404, 'Customer profile not found')
    wallet = await get_or_create_wallet_for_mobile(
        db,
        mobile=payload.mobile,
        driver_name=payload.driver_name,
        customer_id=payload.customer_id,
    )
    wallet.company = payload.company
    await db.commit()
    await db.refresh(wallet)
    return _wallet_dict(wallet)


@router.post('/{wallet_id}/credit')
async def credit_wallet(
    wallet_id: int,
    payload: WalletAdjustRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('wallets.read', 'settings.manage')),
):
    wallet = await db.get(DriverWallet, wallet_id)
    if not wallet:
        raise HTTPException(404, 'Wallet not found')
    tx = await apply_wallet_movement(db, wallet, 'credit', payload.amount, reference=payload.reference or 'TOPUP', note=payload.note)
    await db.commit()
    return {'wallet': _wallet_dict(wallet), 'transaction_id': tx.id, 'balance': wallet.balance}


@router.get('/{wallet_id}/transactions')
async def list_wallet_transactions(
    wallet_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('wallets.read', 'analytics.read')),
):
    wallet = await db.get(DriverWallet, wallet_id)
    if not wallet:
        raise HTTPException(404, 'Wallet not found')
    rows = (
        await db.scalars(
            select(WalletTransaction).where(WalletTransaction.wallet_id == wallet_id).order_by(WalletTransaction.id.desc()).limit(200)
        )
    ).all()
    return [
        {
            'id': t.id,
            'wallet_id': t.wallet_id,
            'type': t.transaction_type,
            'amount': t.amount,
            'balance_after': t.balance_after,
            'reference': t.reference,
            'note': t.note,
            'created_at': t.created_at,
        }
        for t in rows
    ]

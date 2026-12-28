"""Public QR-first charging, verified payment confirmation, payment webhooks, and public complaints."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from secrets import token_hex

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import settings
from ...core.database import get_db
from ...models import (
    Charger,
    ChargingSession,
    Connector,
    CustomerProfile,
    MaintenanceTicket,
    PaymentOrder,
    Station,
    Tariff,
)
from ...ocpp.manager import manager
from ...ocpp.protocol import utc_now_iso
from ...schemas import PaymentOrderCreate
from ...services.payment_gateway import (
    SUPPORTED_PAYMENT_METHODS,
    create_gateway_order,
    gateway_status,
    verify_payment_signature,
    verify_webhook_signature,
)
from ...services.session_service import get_charger_tariff, session_to_dict
from .wallets import apply_wallet_movement, get_or_create_wallet_for_mobile

router = APIRouter(prefix='/public', tags=['public'])
payment_webhook_router = APIRouter(tags=['public'])


class PaymentVerifyPayload(BaseModel):
    gateway_payment_id: str = Field(default='', max_length=120)
    gateway_signature: str = Field(default='', max_length=256)
    connector_no: int = Field(default=1, ge=1)


def complaint_id() -> str:
    return f"VM{datetime.now(timezone.utc).strftime('%y%m%d%H%M')}{token_hex(2).upper()}"


def payment_order_id() -> str:
    return f"CSMO{datetime.now(timezone.utc).strftime('%y%m%d%H%M%S')}{token_hex(3).upper()}"


def clean_mobile(value: str) -> str:
    return re.sub(r'[^0-9+]', '', value)


async def _ensure_customer_for_mobile(db: AsyncSession, mobile: str) -> CustomerProfile:
    existing = await db.scalar(select(CustomerProfile).where(CustomerProfile.mobile == mobile))
    if existing:
        return existing
    now = utc_now_iso()
    cust = CustomerProfile(full_name=f'Driver {mobile[-4:]}', mobile=mobile, status='Active', created_at=now, updated_at=now)
    db.add(cust)
    await db.flush()
    return cust


async def _activate_paid_order(
    db: AsyncSession,
    payment: PaymentOrder,
    charger: Charger,
    *,
    verified_via: str,
    gateway_payment_id: str = '',
    connector_no: int | None = None,
) -> dict:
    """Finalize a verified payment, create a session in 'Starting', and send RemoteStartTransaction."""
    now = utc_now_iso()
    conn_no = connector_no or payment.connector_no or 1
    payment.payment_status = 'Paid'
    payment.verified_via = verified_via
    payment.verified_at = now
    if gateway_payment_id:
        payment.gateway_payment_id = gateway_payment_id
        payment.gateway_reference = gateway_payment_id

    tariff = await get_charger_tariff(db, charger)
    # OCPP 1.6J idTag max length is 20 chars
    raw_tag = re.sub(r'[^A-Za-z0-9]', '', payment.mobile or '') or 'CSGUEST'
    id_tag = f'CS{raw_tag}'[:20]

    transaction_id = f"QR-{int(datetime.now(timezone.utc).timestamp())}-{token_hex(2).upper()}"
    session = ChargingSession(
        transaction_id=transaction_id,
        charger_id=charger.charger_id,
        connector_no=conn_no,
        station_id=charger.station_id,
        mobile=payment.mobile,
        id_tag=id_tag,
        tariff_id=tariff.id if tariff else None,
        tariff_rate_inr_per_kwh=float(tariff.selling_price) if tariff else 0.0,
        session_type='OCPI Roaming' if payment.roaming else payment.payment_method,
        roaming=payment.roaming,
        roaming_partner=payment.roaming_partner,
        payment_network=payment.payment_network,
        started_at=now,
        amount_inr=payment.amount_inr,
        status='Starting',
    )
    db.add(session)
    await db.flush()
    payment.session_id = transaction_id
    await db.commit()

    # Dispatch real RemoteStartTransaction and wait for charger confirmation.
    # Session remains 'Starting' until actual StartTransaction arrives from the charger!
    result = await manager.send_command(
        charger.charger_id,
        'RemoteStartTransaction',
        {'connectorId': conn_no, 'idTag': id_tag},
        initiated_by=f'qr:{payment.mobile}',
    )
    accepted = bool(result.get('confirmed') and result.get('status') == 'Accepted')
    if not accepted:
        session.status = 'AwaitingChargerStart'
        session.end_reason = str(result.get('status', 'NotConnected'))
    else:
        session.end_reason = 'RemoteStartAccepted'
    await db.commit()

    return {
        'order_id': payment.order_id,
        'payment_status': payment.payment_status,
        'verified_via': payment.verified_via,
        'payment_method': payment.payment_method,
        'gateway_reference': payment.gateway_reference,
        'session_id': transaction_id,
        'session_access_token': payment.session_access_token,
        'session_status': session.status,
        'roaming': payment.roaming,
        'roaming_partner': payment.roaming_partner,
        'payment_network': payment.payment_network,
        'ocpp': result,
        'charging_started': accepted,
        'message': (
            'Payment verified and RemoteStartTransaction accepted by charger. Awaiting charger StartTransaction.'
            if accepted
            else 'Payment verified. The charger is offline or did not accept RemoteStartTransaction.'
        ),
    }


@router.get('/chargers/{charger_id}')
async def public_charger(charger_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    station = await db.get(Station, charger.station_id)
    tariff = await get_charger_tariff(db, charger)
    connectors = (
        await db.scalars(select(Connector).where(Connector.charger_id == charger_id).order_by(Connector.connector_no))
    ).all()
    base = str(request.base_url).rstrip('/')
    return {
        'charger': {
            'charger_id': charger.charger_id,
            'status': charger.status,
            'is_online': charger.charger_id in manager.chargers or bool(charger.is_online),
            'power_kw': charger.power_kw,
            'power_type': charger.power_type,
            'model': charger.model,
            'manufacturer': charger.manufacturer,
            'serial_number': charger.serial_number,
            'roaming_available': charger.roaming_available,
            'last_seen': charger.last_seen,
            'station_name': station.name if station else '',
            'station_address': station.address if station else '',
            'tariff': {
                'name': tariff.name,
                'selling_price': tariff.selling_price,
                'per_minute_rate': tariff.per_minute_rate,
                'session_fee': tariff.session_fee,
                'gst_percent': tariff.gst_percent,
            } if tariff else None,
            'connectors': [
                {
                    'connector_no': c.connector_no,
                    'status': c.status,
                    'connector_type': c.connector_type,
                    'current_type': c.current_type,
                    'max_power_kw': c.max_power_kw,
                }
                for c in connectors
            ],
            'qr_url': f'{base}/qr/{charger.charger_id}',
            'whatsapp_business_number': settings.whatsapp_business_number,
            'whatsapp_message': f'I want to use charger {charger.charger_id}',
            'payment_options': ['amount', 'time'],
            'payment_methods': list(SUPPORTED_PAYMENT_METHODS),
            'gateway': gateway_status(),
        }
    }


@router.post('/whatsapp/start')
async def start_whatsapp_flow(charger_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    message = f'I want to use charger {charger.charger_id}'
    return {
        'charger_id': charger_id,
        'message': message,
        'reply': 'Select your charging option',
        'options': ['Pay by amount', 'Pay by charging time'],
        'whatsapp_configured': bool(settings.whatsapp_phone_number_id and settings.whatsapp_access_token),
    }


@router.post('/payment-orders', status_code=201)
async def create_payment_order(order: PaymentOrderCreate, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    charger = await db.scalar(select(Charger).where(Charger.charger_id == order.charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    mobile = clean_mobile(order.mobile)
    if len(re.sub(r'[^0-9]', '', mobile)) < 7:
        raise HTTPException(422, 'Enter a valid customer mobile number')
    if order.roaming and not charger.roaming_available:
        raise HTTPException(409, 'Roaming payment is not available for this charger')
    if order.roaming and not order.roaming_partner.strip():
        raise HTTPException(422, 'A roaming partner is required for roaming payment')

    tariff = await get_charger_tariff(db, charger)
    if order.billing_mode == 'amount':
        amount = round(order.value, 2)
        duration = 0
    else:
        duration = int(order.value)
        per_min = float(tariff.per_minute_rate) if (tariff and tariff.per_minute_rate > 0) else 2.0
        session_fee = float(tariff.session_fee) if tariff else 0.0
        amount = round(max(10.0, duration * per_min + session_fee), 2)

    customer = await _ensure_customer_for_mobile(db, mobile)
    oid = payment_order_id()
    access_token = token_hex(16)
    gw = await create_gateway_order(
        oid,
        amount,
        mobile,
        order.payment_method,
        base_url=str(request.base_url).rstrip('/'),
    )

    payment = PaymentOrder(
        order_id=oid,
        charger_id=order.charger_id,
        connector_no=order.connector_no,
        customer_id=customer.id,
        mobile=mobile,
        billing_mode=order.billing_mode,
        requested_value=order.value,
        amount_inr=amount,
        duration_minutes=duration,
        payment_method=order.payment_method,
        payment_status='Created',
        gateway_provider=gw['gateway_provider'],
        gateway_mode=gw['gateway_mode'],
        gateway_order_id=gw['gateway_order_id'],
        payment_link_url=gw['payment_link_url'],
        roaming=order.roaming,
        roaming_partner=order.roaming_partner.strip(),
        payment_network=order.payment_network,
        session_access_token=access_token,
        created_at=utc_now_iso(),
    )
    db.add(payment)
    await db.commit()
    return {
        'order_id': payment.order_id,
        'charger_id': payment.charger_id,
        'amount_inr': payment.amount_inr,
        'duration_minutes': payment.duration_minutes,
        'payment_method': payment.payment_method,
        'payment_status': payment.payment_status,
        'gateway_provider': payment.gateway_provider,
        'gateway_mode': payment.gateway_mode,
        'gateway_key_id': gw.get('gateway_key_id', ''),
        'checkout_ready': bool(gw.get('checkout_ready', False)),
        'gateway_order_id': payment.gateway_order_id,
        'payment_link_url': payment.payment_link_url,
        'session_access_token': access_token,
        'roaming': payment.roaming,
        'roaming_partner': payment.roaming_partner,
        'payment_network': payment.payment_network,
        'message': 'Payment order created. Complete verified gateway payment or wallet debit to start charging.',
    }


@router.post('/payment-orders/{order_id}/verify')
async def verify_payment(
    order_id: str,
    payload: PaymentVerifyPayload | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Confirm a payment order ONLY with valid wallet debit or HMAC-SHA256 verified gateway signature."""
    payment = await db.scalar(select(PaymentOrder).where(PaymentOrder.order_id == order_id))
    if not payment:
        raise HTTPException(404, 'Payment order not found')
    if payment.payment_status == 'Paid' and payment.session_id:
        return {
            'order_id': order_id,
            'payment_status': 'Paid',
            'session_id': payment.session_id,
            'session_access_token': payment.session_access_token,
            'message': 'Payment already verified.',
        }
    charger = await db.scalar(select(Charger).where(Charger.charger_id == payment.charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')

    body = payload or PaymentVerifyPayload()

    if payment.payment_method == 'Wallet':
        wallet = await get_or_create_wallet_for_mobile(db, mobile=payment.mobile, customer_id=payment.customer_id)
        tx = await apply_wallet_movement(
            db,
            wallet,
            'debit',
            payment.amount_inr,
            reference=payment.order_id,
            note=f'Charging order on {charger.charger_id}',
        )
        return await _activate_paid_order(
            db,
            payment,
            charger,
            verified_via='wallet_debit',
            gateway_payment_id=f'WALLET_TX_{tx.id}',
            connector_no=body.connector_no,
        )

    ok, reason = verify_payment_signature(payment.gateway_order_id, body.gateway_payment_id, body.gateway_signature)
    if not ok:
        payment.payment_status = 'VerificationFailed'
        await db.commit()
        raise HTTPException(403, f'Payment not verified: {reason}')

    return await _activate_paid_order(
        db,
        payment,
        charger,
        verified_via='gateway_signature',
        gateway_payment_id=body.gateway_payment_id,
        connector_no=body.connector_no,
    )


@router.post('/webhooks/payment')
@router.post('/webhooks/razorpay')
@payment_webhook_router.post('/webhooks/razorpay')
async def payment_webhook(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    """Verified Razorpay/gateway webhook handler (idempotent)."""
    raw_body = await request.body()
    sig = request.headers.get('X-Razorpay-Signature') or request.headers.get('X-Payment-Signature') or ''
    ok, reason = verify_webhook_signature(raw_body, sig)
    if not ok:
        raise HTTPException(403, reason)

    try:
        data = json.loads(raw_body.decode('utf-8'))
    except Exception:
        raise HTTPException(400, 'Invalid JSON webhook body')

    event = str(data.get('event', ''))
    payload_obj = data.get('payload') or {}
    entity = (payload_obj.get('payment') or {}).get('entity') or {}
    order_entity = (payload_obj.get('order') or {}).get('entity') or {}
    gw_order_id = str(entity.get('order_id') or order_entity.get('id') or '')
    gw_payment_id = str(entity.get('id') or '')

    if event not in {'payment.captured', 'order.paid'}:
        return {'status': 'ignored', 'event': event}

    payment = await db.scalar(select(PaymentOrder).where(PaymentOrder.gateway_order_id == gw_order_id))
    if not payment:
        raise HTTPException(404, 'Matching payment order not found')
    if payment.payment_status == 'Paid':
        return {'status': 'already_processed', 'order_id': payment.order_id, 'session_id': payment.session_id}

    charger = await db.scalar(select(Charger).where(Charger.charger_id == payment.charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')

    res = await _activate_paid_order(
        db,
        payment,
        charger,
        verified_via='webhook',
        gateway_payment_id=gw_payment_id,
    )
    return {'status': 'processed', **res}


@router.get('/sessions/{session_id}')
async def public_session_status(
    session_id: str,
    token: str = Query(..., min_length=8),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Allow QR customer to monitor their live charging session without installing an app."""
    payment = await db.scalar(
        select(PaymentOrder).where(PaymentOrder.session_id == session_id, PaymentOrder.session_access_token == token)
    )
    if not payment:
        raise HTTPException(403, 'Invalid session access token.')
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id))
    if not session:
        raise HTTPException(404, 'Session not found.')
    return {'session': session_to_dict(session), 'order_id': payment.order_id, 'payment_status': payment.payment_status}


@router.post('/sessions/{session_id}/stop')
async def public_stop_session(
    session_id: str,
    token: str = Query(..., min_length=8),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Allow QR customer to stop their own active charging session via verified access token."""
    payment = await db.scalar(
        select(PaymentOrder).where(PaymentOrder.session_id == session_id, PaymentOrder.session_access_token == token)
    )
    if not payment:
        raise HTTPException(403, 'Invalid session access token.')
    session = await db.scalar(select(ChargingSession).where(ChargingSession.transaction_id == session_id))
    if not session:
        raise HTTPException(404, 'Session not found.')
    if session.status == 'Completed':
        return {'session_id': session_id, 'session_status': 'Completed', 'confirmed': True, 'message': 'Session already completed.'}
    if session.ocpp_transaction_id is None:
        raise HTTPException(409, 'Charger has not confirmed StartTransaction yet.')

    result = await manager.send_command(
        session.charger_id,
        'RemoteStopTransaction',
        {'transactionId': int(session.ocpp_transaction_id)},
        initiated_by=f'qr:{payment.mobile}',
    )
    await db.refresh(session)
    return {
        'session_id': session.transaction_id,
        'session_status': session.status,
        'command_status': result.get('status'),
        'confirmed': bool(result.get('confirmed')),
        'ocpp': result,
    }


@router.post('/complaints', status_code=201)
async def create_public_complaint(
    charger_id: str = Form(...),
    customer_name: str = Form(...),
    customer_phone: str = Form(...),
    customer_email: str = Form(...),
    charger_serial_number: str = Form(''),
    charger_type: str = Form(''),
    charger_details: str = Form(''),
    issue_category: str = Form(...),
    issue_description: str = Form(...),
    complaint_date: str = Form(''),
    repeat_issue: str = Form('No'),
    remarks: str = Form(''),
    attachment_type: str = Form('Upload From Device'),
    attachment_link: str = Form(''),
    attachment: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    if attachment is not None:
        raw_att = await attachment.read()
        if len(raw_att) > 5 * 1024 * 1024:
            raise HTTPException(413, 'Complaint attachment exceeds 5 MiB limit.')
    cid = complaint_id()
    ticket = MaintenanceTicket(
        complaint_id=cid,
        title=f'{issue_category} · {charger_id}',
        charger_id=charger_id,
        priority='High' if issue_category.lower() in {'payment issue', 'payment deducted', 'charger not responding'} else 'Medium',
        status='Open',
        description=issue_description,
        updated_at=datetime.now(timezone.utc).strftime('%m/%d/%Y'),
        customer_name=customer_name.strip(),
        customer_phone=customer_phone.strip(),
        customer_email=customer_email.strip(),
        charger_serial_number=charger_serial_number.strip(),
        charger_type=charger_type.strip(),
        charger_details=charger_details.strip(),
        issue_category=issue_category.strip(),
        complaint_date=complaint_date.strip() or datetime.now(timezone.utc).date().isoformat(),
        repeat_issue=repeat_issue.strip(),
        remarks=remarks.strip(),
        attachment_type=attachment_type.strip(),
        attachment_name=(
            attachment_link.strip()
            if attachment_type == 'Attachment Link'
            else ((attachment.filename or '').strip() if attachment else '')
        ),
    )
    db.add(ticket)
    await db.commit()
    return {'complaint_id': cid, 'status': 'Open', 'message': 'Your complaint has been submitted successfully.'}

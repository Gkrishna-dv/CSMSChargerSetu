"""Official Meta WhatsApp Business Cloud API service (never simulates successful delivery)."""
from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..models import MessageLog
from ..ocpp.protocol import utc_now_iso

CHARGER_MENTION_RE = re.compile(r'charger\s+([A-Za-z0-9][A-Za-z0-9._-]{1,99})', re.IGNORECASE)


def whatsapp_config_status() -> dict[str, Any]:
    return {
        'configured': bool(settings.whatsapp_phone_number_id and settings.whatsapp_access_token),
        'webhook_verify_configured': bool(settings.whatsapp_verify_token),
        'webhook_signature_configured': bool(settings.whatsapp_app_secret),
        'business_number': settings.whatsapp_business_number,
        'api_url': settings.whatsapp_api_url,
    }


def extract_charger_id_from_text(text: str) -> str:
    match = CHARGER_MENTION_RE.search(text or '')
    return match.group(1).strip() if match else ''


def verify_meta_webhook_signature(raw_body: bytes, signature_header: str) -> tuple[bool, str]:
    secret = (settings.whatsapp_app_secret or '').strip()
    if not secret:
        return False, 'WhatsApp app secret is not configured.'
    if not signature_header or not signature_header.startswith('sha256='):
        return False, 'Missing or malformed X-Hub-Signature-256 header.'
    supplied = signature_header.split('=', 1)[1].strip().lower()
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, supplied):
        return False, 'WhatsApp webhook signature mismatch.'
    return True, 'verified'


async def send_whatsapp_message(
    db: AsyncSession,
    *,
    recipient: str,
    message: str,
    template_name: str = '',
    template_params: list[str] | None = None,
    charger_id: str = '',
    session_id: str = '',
) -> dict[str, Any]:
    """Send a message via Meta WhatsApp Cloud API.

    Returns delivered=True ONLY when the Meta API responds with HTTP 2xx and a message ID.
    Never fakes delivery when credentials are missing or the API rejects the request.
    """
    cleaned_to = re.sub(r'[^0-9]', '', recipient or '')
    now = utc_now_iso()

    if not cleaned_to:
        log = MessageLog(
            recipients=recipient,
            message=message,
            template_name=template_name,
            direction='outbound',
            charger_id=charger_id,
            session_id=session_id,
            delivered=False,
            status='invalid_recipient',
            error_detail='Recipient phone number is empty or invalid.',
            created_at=now,
        )
        db.add(log)
        await db.commit()
        return {'delivered': False, 'status': 'invalid_recipient', 'provider_message_id': '', 'error_detail': log.error_detail}

    if not settings.whatsapp_phone_number_id or not settings.whatsapp_access_token:
        err = 'WhatsApp Business API credentials (WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_ACCESS_TOKEN) are not configured.'
        log = MessageLog(
            recipients=cleaned_to,
            message=message,
            template_name=template_name,
            direction='outbound',
            charger_id=charger_id,
            session_id=session_id,
            delivered=False,
            status='not_configured',
            error_detail=err,
            created_at=now,
        )
        db.add(log)
        await db.commit()
        return {'delivered': False, 'status': 'not_configured', 'provider_message_id': '', 'error_detail': err}

    endpoint = f"{settings.whatsapp_api_url.rstrip('/')}/{settings.whatsapp_phone_number_id}/messages"
    headers = {
        'Authorization': f'Bearer {settings.whatsapp_access_token}',
        'Content-Type': 'application/json',
    }
    if template_name:
        body: dict[str, Any] = {
            'messaging_product': 'whatsapp',
            'to': cleaned_to,
            'type': 'template',
            'template': {
                'name': template_name,
                'language': {'code': 'en'},
            },
        }
        if template_params:
            body['template']['components'] = [
                {'type': 'body', 'parameters': [{'type': 'text', 'text': str(p)} for p in template_params]}
            ]
    else:
        body = {
            'messaging_product': 'whatsapp',
            'to': cleaned_to,
            'type': 'text',
            'text': {'body': message},
        }

    delivered = False
    status = 'failed'
    provider_id = ''
    error_detail = ''
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            if 200 <= resp.status_code < 300:
                data = resp.json()
                msgs = data.get('messages') or []
                provider_id = str(msgs[0].get('id', '')) if msgs else ''
                if provider_id:
                    delivered = True
                    status = 'sent'
                else:
                    status = 'unconfirmed'
                    error_detail = 'Meta API returned 2xx without message id.'
            else:
                status = f'http_{resp.status_code}'
                error_detail = resp.text[:300]
    except Exception as exc:
        status = 'transport_error'
        error_detail = str(exc)

    log = MessageLog(
        recipients=cleaned_to,
        message=message,
        template_name=template_name,
        direction='outbound',
        charger_id=charger_id,
        session_id=session_id,
        provider_message_id=provider_id,
        delivered=delivered,
        status=status,
        error_detail=error_detail,
        created_at=now,
    )
    db.add(log)
    await db.commit()
    return {
        'delivered': delivered,
        'status': status,
        'provider_message_id': provider_id,
        'error_detail': error_detail,
    }


def build_event_message(event_type: str, charger_id: str, session_id: str = '', amount_inr: float = 0.0, energy_kwh: float = 0.0, payment_link: str = '', reason: str = '') -> str:
    if event_type == 'payment_link':
        return f'ChargerSetu: Complete payment of ₹{amount_inr:.2f} for charger {charger_id} here: {payment_link}'
    if event_type == 'charging_started':
        return f'ChargerSetu: Charging started on {charger_id}. Session ID: {session_id}.'
    if event_type == 'session_completed':
        return f'ChargerSetu: Charging completed on {charger_id}. Energy: {energy_kwh:.3f} kWh, Total: ₹{amount_inr:.2f}. Session: {session_id}.'
    if event_type == 'failure':
        return f'ChargerSetu: Charging issue on {charger_id} ({reason or "Charger did not respond"}). Support is ready to help.'
    return f'ChargerSetu update for {charger_id}: {reason or session_id}'

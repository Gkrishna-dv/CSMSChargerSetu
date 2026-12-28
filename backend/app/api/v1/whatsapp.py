"""Official WhatsApp Business API admin routes and Meta webhook endpoints."""
from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import settings
from ...core.database import get_db
from ...core.security import require_permission
from ...models import Charger, MessageLog, WhatsAppTemplate
from ...ocpp.protocol import utc_now_iso
from ...services.whatsapp_service import (
    build_event_message,
    extract_charger_id_from_text,
    send_whatsapp_message,
    verify_meta_webhook_signature,
    whatsapp_config_status,
)

router = APIRouter(prefix='/whatsapp', tags=['whatsapp'])
whatsapp_webhook_router = APIRouter(prefix='/webhooks', tags=['whatsapp webhooks'])


class TemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = Field(default='UTILITY', pattern='^(UTILITY|MARKETING|AUTHENTICATION)$')
    language: str = Field(default='en', max_length=16)
    body_preview: str = Field(min_length=1)
    meta_note: str = ''


class NotifyRequest(BaseModel):
    recipient: str = Field(min_length=7, max_length=32)
    event_type: str = Field(pattern='^(payment_link|charging_started|session_completed|failure)$')
    charger_id: str = Field(min_length=1, max_length=100)
    session_id: str = ''
    amount_inr: float = 0.0
    energy_kwh: float = 0.0
    payment_link: str = ''
    reason: str = ''
    template_name: str = ''


@router.get('/status')
async def get_whatsapp_status(_=Depends(require_permission('whatsapp.send', 'settings.manage', 'analytics.read'))):
    return whatsapp_config_status()


@router.get('/templates')
async def list_templates(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('whatsapp.send', 'settings.manage')),
):
    rows = (await db.scalars(select(WhatsAppTemplate).order_by(WhatsAppTemplate.id))).all()
    return [
        {
            'id': t.id,
            'name': t.name,
            'category': t.category,
            'language': t.language,
            'status': t.status,
            'body': t.body_preview,
            'body_preview': t.body_preview,
            'note': t.meta_note,
        }
        for t in rows
    ]


@router.post('/templates', status_code=201)
async def create_template(
    payload: TemplateCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('whatsapp.send', 'settings.manage')),
):
    if await db.scalar(select(WhatsAppTemplate).where(WhatsAppTemplate.name == payload.name.strip())):
        raise HTTPException(409, 'Template name already exists.')
    tpl = WhatsAppTemplate(
        name=payload.name.strip(),
        category=payload.category,
        language=payload.language,
        status='Pending review',
        body_preview=payload.body_preview.strip(),
        meta_note=payload.meta_note.strip(),
    )
    db.add(tpl)
    await db.commit()
    await db.refresh(tpl)
    return {'id': tpl.id, 'name': tpl.name, 'status': tpl.status}


@router.get('/logs')
async def list_message_logs(
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('whatsapp.send', 'analytics.read')),
):
    rows = (await db.scalars(select(MessageLog).order_by(MessageLog.id.desc()).limit(limit))).all()
    return [
        {
            'id': m.id,
            'recipients': m.recipients,
            'message': m.message,
            'template_name': m.template_name,
            'direction': m.direction,
            'charger_id': m.charger_id,
            'session_id': m.session_id,
            'provider_message_id': m.provider_message_id,
            'delivered': bool(m.delivered),
            'status': m.status,
            'error_detail': m.error_detail,
            'created_at': m.created_at,
        }
        for m in rows
    ]


@router.post('/send')
async def send_message(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('whatsapp.send')),
):
    numbers = payload.get('mobile_numbers') or payload.get('numbers') or []
    if isinstance(numbers, str):
        numbers = [n.strip() for n in numbers.replace('\n', ',').split(',') if n.strip()]
    message = str(payload.get('message', '')).strip()
    template_name = str(payload.get('template_name', '')).strip()
    if not numbers or not message:
        raise HTTPException(422, 'At least one mobile number and a message are required.')

    results = []
    for num in numbers:
        res = await send_whatsapp_message(
            db,
            recipient=num,
            message=message,
            template_name=template_name,
            charger_id=str(payload.get('charger_id', '')),
            session_id=str(payload.get('session_id', '')),
        )
        results.append({'recipient': num, **res})

    delivered_count = sum(1 for r in results if r['delivered'])
    return {
        'status': 'sent' if delivered_count == len(results) else ('partial' if delivered_count > 0 else results[0]['status']),
        'delivered_count': delivered_count,
        'recipients': len(results),
        'results': results,
    }


@router.post('/notify')
async def notify_event(
    payload: NotifyRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('whatsapp.send', 'ocpp.operate')),
):
    text = build_event_message(
        payload.event_type,
        payload.charger_id,
        session_id=payload.session_id,
        amount_inr=payload.amount_inr,
        energy_kwh=payload.energy_kwh,
        payment_link=payload.payment_link,
        reason=payload.reason,
    )
    res = await send_whatsapp_message(
        db,
        recipient=payload.recipient,
        message=text,
        template_name=payload.template_name,
        charger_id=payload.charger_id,
        session_id=payload.session_id,
    )
    return {'event_type': payload.event_type, 'message': text, **res}


@whatsapp_webhook_router.get('/whatsapp')
async def verify_whatsapp_webhook(
    hub_mode: str = Query(default='', alias='hub.mode'),
    hub_verify_token: str = Query(default='', alias='hub.verify_token'),
    hub_challenge: str = Query(default='', alias='hub.challenge'),
):
    expected = (settings.whatsapp_verify_token or '').strip()
    if not expected:
        raise HTTPException(503, 'WhatsApp webhook verify token is not configured.')
    if hub_mode == 'subscribe' and hub_verify_token == expected:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(403, 'Webhook verification token mismatch.')


@whatsapp_webhook_router.post('/whatsapp')
async def receive_whatsapp_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw_body = await request.body()
    sig = request.headers.get('X-Hub-Signature-256', '')
    ok, reason = verify_meta_webhook_signature(raw_body, sig)
    if not ok:
        raise HTTPException(403, reason)

    try:
        data = json.loads(raw_body.decode('utf-8'))
    except Exception:
        raise HTTPException(400, 'Invalid JSON payload')

    handled: list[dict] = []
    base = str(request.base_url).rstrip('/')
    for entry in data.get('entry') or []:
        for change in entry.get('changes') or []:
            value = change.get('value') or {}
            for msg in value.get('messages') or []:
                sender = str(msg.get('from', ''))
                text_body = str((msg.get('text') or {}).get('body', ''))
                charger_id = extract_charger_id_from_text(text_body)
                db.add(
                    MessageLog(
                        recipients=sender,
                        message=text_body,
                        direction='inbound',
                        charger_id=charger_id,
                        provider_message_id=str(msg.get('id', '')),
                        delivered=True,
                        status='received',
                        created_at=utc_now_iso(),
                    )
                )
                await db.commit()

                reply_info: dict = {'from': sender, 'charger_id': charger_id, 'charger_found': False, 'reply_delivered': False}
                if charger_id:
                    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
                    if charger:
                        reply_info['charger_found'] = True
                        qr_link = f'{base}/qr/{charger.charger_id}'
                        reply_text = f'ChargerSetu: Charger {charger.charger_id} ({charger.power_kw:g} kW) is {charger.status}. Choose charging option & pay here: {qr_link}'
                        send_res = await send_whatsapp_message(
                            db, recipient=sender, message=reply_text, charger_id=charger.charger_id
                        )
                        reply_info['reply_delivered'] = send_res['delivered']
                        reply_info['reply_status'] = send_res['status']
                        reply_info['qr_link'] = qr_link
                handled.append(reply_info)

    return {'status': 'ok', 'handled': handled}

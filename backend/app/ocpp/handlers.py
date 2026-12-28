"""WebSocket endpoints for OCPP 1.6J chargers and authenticated dashboard live streams."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pwdlib import PasswordHash
from sqlalchemy import select

from ..core.config import settings
from ..core.database import SessionLocal
from ..models.auth import AuthSession, AuthWebSocketTicket, UserAccount
from ..models.charger import Charger
from .manager import manager
from .protocol import SUPPORTED_SUBPROTOCOLS, make_call_error

router = APIRouter()
password_hasher = PasswordHash.recommended()


def _negotiate_subprotocol(ws: WebSocket) -> str:
    header = ws.headers.get('sec-websocket-protocol', '')
    if not header:
        return ''
    requested = [item.strip() for item in header.split(',') if item.strip()]
    for proto in SUPPORTED_SUBPROTOCOLS:
        for req in requested:
            if req.lower() == proto:
                return req
    return ''


def _parse_basic_auth(header: str | None) -> tuple[str, str] | None:
    if not header:
        return None
    parts = header.strip().split(' ', 1)
    if len(parts) != 2 or parts[0].lower() != 'basic':
        return None
    try:
        decoded = base64.b64decode(parts[1]).decode('utf-8')
    except Exception:
        return None
    if ':' not in decoded:
        return None
    username, password = decoded.split(':', 1)
    return username, password


async def authenticate_charger_socket(ws: WebSocket, charger_id: str) -> tuple[bool, int, str, str]:
    """Authenticate an incoming charger WebSocket before accepting.

    Returns (allowed, close_code, reason, auth_method).
    """
    cleaned_id = charger_id.strip()
    if not cleaned_id or len(cleaned_id) > 100:
        return False, 4400, 'Invalid charger ID', 'none'

    async with SessionLocal() as db:
        charger = await db.scalar(select(Charger).where(Charger.charger_id == cleaned_id))

    if charger is None:
        if settings.ocpp_allow_unregistered:
            return True, 0, '', 'unregistered_dev'
        return False, 4404, 'Charger is not registered in CSMS', 'rejected'

    if not charger.auth_enabled:
        return False, 4403, 'Charger connection is disabled by administrator', 'disabled'

    secret_hash = (charger.auth_secret_hash or '').strip()
    if secret_hash or settings.ocpp_require_secret:
        if not secret_hash:
            return False, 4401, 'Device authentication secret is required but not configured', 'missing_secret'
        creds = _parse_basic_auth(ws.headers.get('authorization'))
        if creds is None:
            return False, 4401, 'Missing HTTP Basic Authorization header', 'missing_auth'
        username, password = creds
        if not hmac.compare_digest(username, cleaned_id):
            return False, 4401, 'Authorization username does not match charger ID', 'bad_username'
        try:
            valid = password_hasher.verify(password, secret_hash)
        except Exception:
            valid = False
        if not valid:
            return False, 4401, 'Invalid charger authentication secret', 'bad_secret'
        return True, 0, '', 'basic_auth'

    return True, 0, '', 'registered_id'


async def dashboard_user_allowed(ws: WebSocket) -> bool:
    raw_token = ws.cookies.get('chargerset_session')
    raw_ticket = ws.query_params.get('ticket', '')
    if not raw_token or not raw_ticket:
        return False
    token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
    ticket_hash = hashlib.sha256(raw_ticket.encode('utf-8')).hexdigest()
    async with SessionLocal() as db:
        session = await db.get(AuthSession, token_hash)
        if not session:
            return False
        expires_at = session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            return False
        ticket = await db.scalar(
            select(AuthWebSocketTicket)
            .where(AuthWebSocketTicket.ticket_hash == ticket_hash)
            .with_for_update()
        )
        if not ticket or not hmac.compare_digest(ticket.session_token_hash, session.token_hash):
            return False
        ticket_expires_at = ticket.expires_at
        if ticket_expires_at.tzinfo is None:
            ticket_expires_at = ticket_expires_at.replace(tzinfo=timezone.utc)
        if ticket_expires_at <= datetime.now(timezone.utc):
            return False
        user = await db.get(UserAccount, session.user_id)
        await db.delete(ticket)
        await db.commit()
        return bool(user and user.is_active)


@router.websocket('/ws/ocpp/{charger_id}')
async def ocpp_socket(ws: WebSocket, charger_id: str):
    remote_addr = f'{ws.client.host}:{ws.client.port}' if ws.client else ''
    subprotocol = _negotiate_subprotocol(ws)

    allowed, close_code, reason, auth_method = await authenticate_charger_socket(ws, charger_id)
    if not allowed:
        await manager.record_connection_attempt_event(
            charger_id,
            'auth_failed' if close_code == 4401 else 'rejected',
            remote_address=remote_addr,
            subprotocol=subprotocol,
            close_code=close_code,
            reason=reason,
        )
        await ws.close(code=close_code, reason=reason)
        return

    conn = await manager.connect_charger(
        charger_id,
        ws,
        subprotocol=subprotocol,
        remote_address=remote_addr,
        auth_method=auth_method,
    )
    disconnect_code = 1000
    disconnect_reason = 'WebSocket disconnected'
    try:
        while True:
            raw = await ws.receive_text()
            try:
                frame = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json(make_call_error('invalid', 'FormationViolation', 'Frame must be valid JSON'))
                continue
            await manager.handle_frame(charger_id, ws, frame)
    except WebSocketDisconnect as exc:
        disconnect_code = exc.code
        disconnect_reason = exc.reason or f'WebSocket disconnected ({exc.code})'
    except Exception as exc:
        disconnect_code = 1011
        disconnect_reason = f'WebSocket error: {exc}'
    finally:
        with anyio.CancelScope(shield=True):
            await manager.disconnect_charger(
                charger_id,
                conn.connection_id,
                close_code=disconnect_code,
                reason=disconnect_reason,
            )


@router.websocket('/ws/dashboard')
async def dashboard_socket(ws: WebSocket):
    if not await dashboard_user_allowed(ws):
        await ws.close(code=4401, reason='Authentication required')
        return
    await manager.connect_dashboard(ws)
    try:
        await ws.send_json({'type': 'connected', 'message': 'ChargerSetu live dashboard stream ready'})
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect_dashboard(ws)

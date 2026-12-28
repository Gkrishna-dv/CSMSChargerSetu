"""ChargerSetu OCPP 1.6J Connection Manager and Message Engine."""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
import json
import time
import uuid
from typing import Any

from fastapi import WebSocket
from sqlalchemy import select

from ..core.config import settings
from ..core.database import SessionLocal
from ..models.charger import (
    Charger,
    ChargerConnectionEvent,
    Connector,
    OcppCommandRecord,
    OcppLog,
    StatusIncident,
)
from ..models.session import ChargingSession
from ..models.upgrade import FirmwareJob, FirmwareStatusEvent
from ..services.rfid_service import authorize_id_tag
from ..services.session_service import (
    ensure_connector,
    mark_active_sessions_interrupted,
    record_meter_values,
    session_to_dict,
    start_session_from_ocpp,
    stop_session_from_ocpp,
)
from .protocol import (
    CALL,
    CALLERROR,
    CALLRESULT,
    SUPPORTED_CP_ACTIONS,
    VALID_CONNECTOR_STATUSES,
    make_call,
    make_call_error,
    make_call_result,
    parse_iso_utc,
    parse_meter_values,
    utc_now_iso,
    validate_incoming_frame,
    validate_remote_command,
)


@dataclass
class ChargerConnection:
    charger_id: str
    ws: WebSocket
    connection_id: str
    connected_at: str
    connected_monotonic: float
    remote_address: str = ''
    subprotocol: str = ''
    auth_method: str = 'registered'
    last_heartbeat: str = ''
    last_communication: str = ''


@dataclass
class PendingCommand:
    future: asyncio.Future
    charger_id: str
    action: str
    started_monotonic: float
    message_id: str


def _safe_json(obj: Any) -> str:
    try:
        return json.dumps(obj, default=str)
    except Exception:
        return '{}'


def _format_duration(seconds: int) -> str:
    if seconds < 60:
        return f'{seconds}s'
    minutes, rem = divmod(seconds, 60)
    if minutes < 60:
        return f'{minutes}m {rem}s'
    hours, rem_m = divmod(minutes, 60)
    return f'{hours}h {rem_m}m'


class OcppManager:
    def __init__(self) -> None:
        self.chargers: dict[str, ChargerConnection] = {}
        self.dashboard_clients: set[WebSocket] = set()
        self.pending: dict[str, PendingCommand] = {}
        self.logs: deque[dict[str, Any]] = deque(maxlen=max(100, settings.ocpp_log_buffer_size))
        self._watchdog_task: asyncio.Task | None = None

    async def check_stale_heartbeats(self, timeout_seconds: float | None = None) -> list[str]:
        """Detect connected chargers silent beyond the configured heartbeat timeout and mark them offline."""
        limit = float(timeout_seconds if timeout_seconds is not None else settings.ocpp_heartbeat_timeout_seconds)
        if limit <= 0:
            return []
        now_dt = parse_iso_utc(utc_now_iso())
        timed_out: list[tuple[str, ChargerConnection]] = []
        for cid, conn in list(self.chargers.items()):
            last_ref = parse_iso_utc(conn.last_communication or conn.connected_at)
            if now_dt and last_ref and (now_dt - last_ref).total_seconds() > limit:
                timed_out.append((cid, conn))
        disconnected_ids: list[str] = []
        for cid, conn in timed_out:
            try:
                await conn.ws.close(code=4008, reason='Heartbeat timeout')
            except Exception:
                pass
            await self.disconnect_charger(cid, conn.connection_id, close_code=4008, reason='Heartbeat timeout')
            disconnected_ids.append(cid)
        return disconnected_ids

    def start_watchdog(self, interval_seconds: float = 30.0) -> None:
        if self._watchdog_task is not None and not self._watchdog_task.done():
            return

        async def _loop() -> None:
            while True:
                try:
                    await asyncio.sleep(interval_seconds)
                    await self.check_stale_heartbeats()
                except asyncio.CancelledError:
                    break
                except Exception:
                    # Recover automatically on transient DB/runtime errors instead of dying silently.
                    await asyncio.sleep(min(interval_seconds, 5.0))

        self._watchdog_task = asyncio.create_task(_loop(), name='ocpp-heartbeat-watchdog')

    async def stop_watchdog(self) -> None:
        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except asyncio.CancelledError:
                pass
            self._watchdog_task = None

    # ── Dashboard Live Stream ─────────────────────────────────────────────────

    async def connect_dashboard(self, ws: WebSocket) -> None:
        await ws.accept()
        self.dashboard_clients.add(ws)

    async def disconnect_dashboard(self, ws: WebSocket) -> None:
        self.dashboard_clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        event = {'at': utc_now_iso(), **payload}
        self.logs.append(event)
        stale: list[WebSocket] = []
        for ws in tuple(self.dashboard_clients):
            try:
                await ws.send_json(event)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.dashboard_clients.discard(ws)

    # ── Persistence Helpers ───────────────────────────────────────────────────

    async def _persist_log(
        self,
        charger_id: str,
        action: str,
        direction: str,
        message: Any,
        *,
        level: str = 'INFO',
        message_id: str = '',
        frame_type: str = '',
        status: str = '',
        error_code: str = '',
        error_description: str = '',
        duration_ms: int | None = None,
        timestamp: str | None = None,
    ) -> None:
        ts = timestamp or utc_now_iso()
        msg_str = message if isinstance(message, str) else _safe_json(message)
        try:
            async with SessionLocal() as db:
                db.add(
                    OcppLog(
                        charger_id=charger_id,
                        timestamp=ts,
                        level=level,
                        action=action,
                        direction=direction,
                        message_id=message_id,
                        frame_type=frame_type,
                        status=status,
                        error_code=error_code,
                        error_description=error_description,
                        duration_ms=duration_ms,
                        message=msg_str,
                    )
                )
                await db.commit()
        except Exception:
            # Never break live WebSocket processing because of a transient log write error.
            pass

    async def record_connection_attempt_event(
        self,
        charger_id: str,
        event_type: str,
        *,
        connection_id: str = '',
        remote_address: str = '',
        subprotocol: str = '',
        close_code: int | None = None,
        reason: str = '',
    ) -> None:
        ts = utc_now_iso()
        try:
            async with SessionLocal() as db:
                db.add(
                    ChargerConnectionEvent(
                        charger_id=charger_id,
                        event_type=event_type,
                        connection_id=connection_id,
                        remote_address=remote_address,
                        subprotocol=subprotocol,
                        close_code=close_code,
                        reason=reason,
                        connected_at=ts,
                        disconnected_at=ts if event_type in {'auth_failed', 'rejected'} else '',
                    )
                )
                await db.commit()
        except Exception:
            pass

    # ── Charger Connection & Reconnection Registry ────────────────────────────

    async def connect_charger(
        self,
        charger_id: str,
        ws: WebSocket,
        *,
        subprotocol: str = '',
        remote_address: str = '',
        auth_method: str = 'registered',
    ) -> ChargerConnection:
        connection_id = str(uuid.uuid4())
        now_iso = utc_now_iso()
        now_mono = time.monotonic()

        previous = self.chargers.get(charger_id)
        is_reconnect = previous is not None
        if previous is not None:
            # Supersede stale socket cleanly without letting its teardown wipe the new connection.
            try:
                await previous.ws.close(code=4000, reason='Superseded by newer connection')
            except Exception:
                pass
            await self._close_connection_event(
                previous.charger_id,
                previous.connection_id,
                close_code=4000,
                reason='Superseded by newer connection',
                event_type='superseded',
            )
            # Cancel any pending commands attached to the old socket so callers fail fast.
            for mid, pending in list(self.pending.items()):
                if pending.charger_id == charger_id and not pending.future.done():
                    pending.future.set_result({
                        'status': 'Disconnected',
                        'messageId': mid,
                        'detail': 'Charger reconnected before responding to the previous command.',
                    })

        if subprotocol:
            await ws.accept(subprotocol=subprotocol)
        else:
            await ws.accept()

        conn = ChargerConnection(
            charger_id=charger_id,
            ws=ws,
            connection_id=connection_id,
            connected_at=now_iso,
            connected_monotonic=now_mono,
            remote_address=remote_address,
            subprotocol=subprotocol or '',
            auth_method=auth_method,
            last_communication=now_iso,
        )
        self.chargers[charger_id] = conn

        async with SessionLocal() as db:
            charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
            if charger is not None:
                charger.is_online = True
                if charger.status == 'Offline':
                    charger.status = 'Online'
                charger.last_seen = now_iso
                charger.last_communication = now_iso
                if subprotocol:
                    charger.ocpp_protocol = subprotocol
                charger.updated_at = now_iso

                # Close open Offline incident if one exists.
                open_offline = (
                    await db.scalars(
                        select(StatusIncident).where(
                            StatusIncident.charger_id == charger_id,
                            StatusIncident.status == 'Offline',
                            StatusIncident.resolved.is_(False),
                        )
                    )
                ).all()
                for incident in open_offline:
                    incident.ended_at = now_iso
                    incident.resolved = True
                    start_dt = parse_iso_utc(incident.started_at)
                    end_dt = parse_iso_utc(now_iso)
                    if start_dt and end_dt:
                        incident.duration = _format_duration(max(0, int((end_dt - start_dt).total_seconds())))

            db.add(
                ChargerConnectionEvent(
                    charger_id=charger_id,
                    event_type='reconnected' if is_reconnect else 'connected',
                    connection_id=connection_id,
                    remote_address=remote_address,
                    subprotocol=subprotocol or '',
                    reason='Reconnected (superseded previous session)' if is_reconnect else 'WebSocket connected',
                    connected_at=now_iso,
                )
            )
            await db.commit()

        await self._persist_log(
            charger_id,
            'Reconnected' if is_reconnect else 'Connected',
            'system',
            {'connectionId': connection_id, 'subprotocol': subprotocol, 'remoteAddress': remote_address, 'authMethod': auth_method},
            frame_type='EVENT',
            status='Online',
            timestamp=now_iso,
        )
        await self.broadcast({
            'type': 'charger_connected',
            'chargerId': charger_id,
            'connectionId': connection_id,
            'reconnected': is_reconnect,
            'subprotocol': subprotocol,
            'status': 'Online',
        })
        return conn

    async def _close_connection_event(
        self,
        charger_id: str,
        connection_id: str,
        *,
        close_code: int | None = None,
        reason: str = '',
        event_type: str = 'disconnected',
    ) -> None:
        now_iso = utc_now_iso()
        try:
            async with SessionLocal() as db:
                ev = await db.scalar(
                    select(ChargerConnectionEvent)
                    .where(
                        ChargerConnectionEvent.charger_id == charger_id,
                        ChargerConnectionEvent.connection_id == connection_id,
                    )
                    .order_by(ChargerConnectionEvent.id.desc())
                )
                if ev is not None and not ev.disconnected_at:
                    ev.disconnected_at = now_iso
                    ev.close_code = close_code
                    if reason:
                        ev.reason = reason
                    start_dt = parse_iso_utc(ev.connected_at)
                    end_dt = parse_iso_utc(now_iso)
                    if start_dt and end_dt:
                        ev.duration_seconds = max(0, int((end_dt - start_dt).total_seconds()))
                    if event_type == 'superseded':
                        ev.event_type = 'superseded'
                    await db.commit()
        except Exception:
            pass

    async def disconnect_charger(
        self,
        charger_id: str,
        connection_id: str | None = None,
        *,
        close_code: int | None = None,
        reason: str = 'WebSocket disconnected',
    ) -> None:
        current = self.chargers.get(charger_id)
        if connection_id and current is not None and current.connection_id != connection_id:
            # This disconnect came from an older superseded socket; do not disturb the active socket.
            await self._close_connection_event(charger_id, connection_id, close_code=close_code, reason=reason, event_type='superseded')
            return

        if current is not None:
            self.chargers.pop(charger_id, None)

        now_iso = utc_now_iso()
        if connection_id:
            await self._close_connection_event(charger_id, connection_id, close_code=close_code, reason=reason)

        # Fail any pending commands awaiting this charger.
        for mid, pending in list(self.pending.items()):
            if pending.charger_id == charger_id and not pending.future.done():
                pending.future.set_result({
                    'status': 'Disconnected',
                    'messageId': mid,
                    'detail': 'Charger disconnected before returning CALLRESULT.',
                })

        interrupted_sessions = []
        async with SessionLocal() as db:
            charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
            if charger is not None:
                charger.is_online = False
                charger.status = 'Offline'
                charger.last_seen = now_iso
                charger.updated_at = now_iso

                connectors = (await db.scalars(select(Connector).where(Connector.charger_id == charger_id))).all()
                for c in connectors:
                    c.status = 'Offline'
                    c.last_status_at = now_iso

                db.add(
                    StatusIncident(
                        charger_id=charger_id,
                        connector_no=0,
                        status='Offline',
                        error_code='NoError',
                        info=reason,
                        started_at=now_iso,
                        resolved=False,
                    )
                )
                interrupted_sessions = await mark_active_sessions_interrupted(db, charger_id, reason='ChargerDisconnected')
            await db.commit()

        await self._persist_log(
            charger_id,
            'Disconnected',
            'system',
            {'connectionId': connection_id, 'closeCode': close_code, 'reason': reason, 'interruptedSessions': len(interrupted_sessions)},
            level='WARN',
            frame_type='EVENT',
            status='Offline',
            timestamp=now_iso,
        )
        await self.broadcast({
            'type': 'charger_disconnected',
            'chargerId': charger_id,
            'connectionId': connection_id,
            'status': 'Offline',
            'interruptedSessions': [s.transaction_id for s in interrupted_sessions],
        })

    def list_connected(self) -> list[dict[str, Any]]:
        now_mono = time.monotonic()
        return [
            {
                'charger_id': conn.charger_id,
                'connection_id': conn.connection_id,
                'connected_at': conn.connected_at,
                'uptime_seconds': max(0, int(now_mono - conn.connected_monotonic)),
                'remote_address': conn.remote_address,
                'subprotocol': conn.subprotocol,
                'auth_method': conn.auth_method,
                'last_heartbeat': conn.last_heartbeat,
                'last_communication': conn.last_communication,
            }
            for conn in self.chargers.values()
        ]

    # ── Outgoing Remote Commands (CSMS -> Charge Point) ───────────────────────

    async def send_command(
        self,
        charger_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
        initiated_by: str = 'operator',
    ) -> dict[str, Any]:
        normalized, validation_error = validate_remote_command(action, payload or {})
        if validation_error:
            return {
                'status': 'ValidationError',
                'detail': validation_error,
                'live': charger_id in self.chargers,
                'confirmed': False,
            }

        conn = self.chargers.get(charger_id)
        message_id = str(uuid.uuid4())
        created_at = utc_now_iso()
        effective_timeout = timeout if timeout is not None else settings.ocpp_command_timeout_seconds

        # Record command attempt even if charger is offline (honest status: NotConnected).
        async with SessionLocal() as db:
            charger_exists = await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id))
            if charger_exists is not None:
                db.add(
                    OcppCommandRecord(
                        message_id=message_id,
                        charger_id=charger_id,
                        action=action,
                        request_json=_safe_json(normalized),
                        status='Pending' if conn else 'NotConnected',
                        error_description='' if conn else 'No live OCPP WebSocket for this charger; command was not sent.',
                        initiated_by=initiated_by,
                        created_at=created_at,
                        responded_at='' if conn else created_at,
                    )
                )
                await db.commit()

        if not conn:
            await self._persist_log(
                charger_id,
                action,
                'sent',
                normalized,
                level='WARN',
                message_id=message_id,
                frame_type='CALL',
                status='NotConnected',
                error_description='Charger not connected; command not dispatched.',
            )
            return {
                'status': 'NotConnected',
                'messageId': message_id,
                'detail': 'No live OCPP WebSocket for this charger; no command was sent.',
                'live': False,
                'confirmed': False,
            }

        future = asyncio.get_running_loop().create_future()
        pending = PendingCommand(
            future=future,
            charger_id=charger_id,
            action=action,
            started_monotonic=time.monotonic(),
            message_id=message_id,
        )
        self.pending[message_id] = pending

        await self._persist_log(
            charger_id,
            action,
            'sent',
            normalized,
            message_id=message_id,
            frame_type='CALL',
            status='Sent',
        )
        await self.broadcast({
            'type': 'ocpp_log',
            'chargerId': charger_id,
            'messageId': message_id,
            'direction': 'sent',
            'frameType': 'CALL',
            'action': action,
            'payload': normalized,
            'level': 'INFO',
        })

        try:
            await conn.ws.send_json(make_call(message_id, action, normalized))
            result = await asyncio.wait_for(future, timeout=effective_timeout)
        except asyncio.TimeoutError:
            result = {
                'status': 'Timeout',
                'messageId': message_id,
                'detail': f'Charger did not return a CALLRESULT within {effective_timeout:g}s.',
                'confirmed': False,
            }
        except Exception as exc:
            result = {
                'status': 'SendError',
                'messageId': message_id,
                'detail': f'Failed to dispatch command over WebSocket: {exc}',
                'confirmed': False,
            }
        finally:
            self.pending.pop(message_id, None)

        duration_ms = max(0, int((time.monotonic() - pending.started_monotonic) * 1000))
        responded_at = utc_now_iso()
        final_status = str(result.get('status', 'Unknown'))
        confirmed = result.get('frameType') == 'CALLRESULT'
        result.setdefault('messageId', message_id)
        result['durationMs'] = duration_ms
        result['confirmed'] = confirmed
        result['live'] = charger_id in self.chargers

        # Update persistent command record with actual charger outcome.
        try:
            async with SessionLocal() as db:
                cmd = await db.scalar(select(OcppCommandRecord).where(OcppCommandRecord.message_id == message_id))
                if cmd is not None:
                    cmd.status = final_status
                    cmd.response_json = _safe_json(result.get('payload', result))
                    cmd.error_code = str(result.get('errorCode', ''))
                    cmd.error_description = str(result.get('description', result.get('detail', '')))
                    cmd.responded_at = responded_at
                    cmd.duration_ms = duration_ms
                    await db.commit()
        except Exception:
            pass

        # Apply side effects ONLY after receiving genuine device confirmation.
        if confirmed:
            await self._apply_confirmed_command_effects(charger_id, action, normalized, result)

        await self.broadcast({
            'type': 'command_updated',
            'chargerId': charger_id,
            'messageId': message_id,
            'action': action,
            'status': final_status,
            'confirmed': confirmed,
            'durationMs': duration_ms,
            'result': result,
        })
        return result

    async def _apply_confirmed_command_effects(
        self,
        charger_id: str,
        action: str,
        request_payload: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        resp = result.get('payload') if isinstance(result.get('payload'), dict) else {}
        status = str(resp.get('status', result.get('status', '')))
        try:
            async with SessionLocal() as db:
                charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
                if charger is None:
                    return

                if action == 'GetConfiguration':
                    config = {}
                    try:
                        config = json.loads(charger.configuration_json or '{}')
                    except json.JSONDecodeError:
                        config = {}
                    for item in resp.get('configurationKey') or []:
                        if isinstance(item, dict) and 'key' in item:
                            config[str(item['key'])] = {
                                'value': item.get('value'),
                                'readonly': bool(item.get('readonly', False)),
                            }
                    charger.configuration_json = _safe_json(config)
                    charger.updated_at = utc_now_iso()
                    await db.commit()

                elif action == 'ChangeConfiguration' and status in {'Accepted', 'RebootRequired'}:
                    config = {}
                    try:
                        config = json.loads(charger.configuration_json or '{}')
                    except json.JSONDecodeError:
                        config = {}
                    key = str(request_payload.get('key', ''))
                    if key:
                        config[key] = {'value': request_payload.get('value'), 'readonly': False}
                        charger.configuration_json = _safe_json(config)
                        charger.updated_at = utc_now_iso()
                        await db.commit()

                elif action == 'ChangeAvailability' and status in {'Accepted', 'Scheduled'}:
                    avail = str(request_payload.get('type', 'Operative'))
                    connector_id = int(request_payload.get('connectorId', 0))
                    if connector_id == 0:
                        charger.availability = avail
                        charger.updated_at = utc_now_iso()
                    else:
                        connector = await ensure_connector(db, charger, connector_id)
                        connector.availability = avail
                        if status == 'Accepted' and avail == 'Inoperative' and connector.status == 'Available':
                            connector.status = 'Unavailable'
                        elif status == 'Accepted' and avail == 'Operative' and connector.status == 'Unavailable':
                            connector.status = 'Available'
                    await db.commit()

                elif action == 'RemoteStopTransaction' and status == 'Accepted':
                    tx_id = int(request_payload['transactionId'])
                    session = await db.scalar(
                        select(ChargingSession).where(ChargingSession.ocpp_transaction_id == tx_id)
                    )
                    if session is not None and session.status == 'Charging':
                        session.status = 'Stopping'
                        await db.commit()
        except Exception:
            pass

    # ── Incoming Frame Handling (Charge Point -> CSMS) ────────────────────────

    async def handle_frame(self, charger_id: str, ws: WebSocket, frame: Any) -> None:
        err_code, err_desc, err_mid = validate_incoming_frame(frame)
        if err_code:
            await self._persist_log(
                charger_id,
                'InvalidFrame',
                'received',
                frame,
                level='ERROR',
                message_id=err_mid or 'invalid',
                error_code=err_code,
                error_description=err_desc or '',
            )
            await ws.send_json(make_call_error(err_mid or 'invalid', err_code, err_desc or 'Invalid frame'))
            return

        now_iso = utc_now_iso()
        conn = self.chargers.get(charger_id)
        if conn is not None:
            conn.last_communication = now_iso

        kind = frame[0]
        message_id = str(frame[1])

        if kind == CALLRESULT:
            await self._handle_call_result(charger_id, message_id, frame[2], now_iso)
            return

        if kind == CALLERROR:
            error_code = str(frame[2]) if len(frame) > 2 else 'InternalError'
            error_desc = str(frame[3]) if len(frame) > 3 else 'OCPP CALLERROR'
            error_details = frame[4] if len(frame) > 4 and isinstance(frame[4], dict) else {}
            await self._handle_call_error(charger_id, message_id, error_code, error_desc, error_details, now_iso)
            return

        if kind == CALL:
            action = str(frame[2])
            payload = frame[3] if isinstance(frame[3], dict) else {}
            await self._handle_call(charger_id, ws, message_id, action, payload, now_iso)

    async def _handle_call_result(self, charger_id: str, message_id: str, payload: dict[str, Any], now_iso: str) -> None:
        pending = self.pending.get(message_id)
        if pending is None:
            await self._persist_log(
                charger_id,
                'UnmatchedCallResult',
                'received',
                payload,
                level='WARN',
                message_id=message_id,
                frame_type='CALLRESULT',
                error_description='Received CALLRESULT with unknown or expired messageId.',
                timestamp=now_iso,
            )
            return
        if pending.charger_id != charger_id:
            # Strict correlation check: never allow one charger to answer another charger's command.
            await self._persist_log(
                charger_id,
                pending.action,
                'received',
                payload,
                level='ERROR',
                message_id=message_id,
                frame_type='CALLRESULT',
                error_code='SecurityError',
                error_description=f'CALLRESULT correlation mismatch (expected {pending.charger_id}).',
                timestamp=now_iso,
            )
            return

        duration_ms = max(0, int((time.monotonic() - pending.started_monotonic) * 1000))
        status = str(payload.get('status', 'Accepted' if 'configurationKey' in payload else 'OK'))
        await self._persist_log(
            charger_id,
            pending.action,
            'received',
            payload,
            level='INFO' if status in {'Accepted', 'OK', 'Unlocked', 'Scheduled', 'RebootRequired'} else 'WARN',
            message_id=message_id,
            frame_type='CALLRESULT',
            status=status,
            duration_ms=duration_ms,
            timestamp=now_iso,
        )
        await self.broadcast({
            'type': 'ocpp_log',
            'chargerId': charger_id,
            'messageId': message_id,
            'direction': 'received',
            'frameType': 'CALLRESULT',
            'action': pending.action,
            'status': status,
            'payload': payload,
            'durationMs': duration_ms,
            'level': 'INFO',
        })
        if not pending.future.done():
            pending.future.set_result({
                'status': status,
                'frameType': 'CALLRESULT',
                'payload': payload,
                'messageId': message_id,
            })

    async def _handle_call_error(
        self,
        charger_id: str,
        message_id: str,
        error_code: str,
        error_desc: str,
        error_details: dict[str, Any],
        now_iso: str,
    ) -> None:
        pending = self.pending.get(message_id)
        if pending is None or pending.charger_id != charger_id:
            await self._persist_log(
                charger_id,
                'UnmatchedCallError',
                'received',
                {'errorCode': error_code, 'description': error_desc, 'details': error_details},
                level='ERROR',
                message_id=message_id,
                frame_type='CALLERROR',
                error_code=error_code,
                error_description=error_desc,
                timestamp=now_iso,
            )
            return

        duration_ms = max(0, int((time.monotonic() - pending.started_monotonic) * 1000))
        await self._persist_log(
            charger_id,
            pending.action,
            'received',
            {'errorCode': error_code, 'description': error_desc, 'details': error_details},
            level='ERROR',
            message_id=message_id,
            frame_type='CALLERROR',
            status='CallError',
            error_code=error_code,
            error_description=error_desc,
            duration_ms=duration_ms,
            timestamp=now_iso,
        )
        await self.broadcast({
            'type': 'ocpp_log',
            'chargerId': charger_id,
            'messageId': message_id,
            'direction': 'received',
            'frameType': 'CALLERROR',
            'action': pending.action,
            'status': 'CallError',
            'errorCode': error_code,
            'errorDescription': error_desc,
            'level': 'ERROR',
        })
        if not pending.future.done():
            pending.future.set_result({
                'status': 'CallError',
                'frameType': 'CALLERROR',
                'errorCode': error_code,
                'description': error_desc,
                'details': error_details,
                'messageId': message_id,
            })

    async def _handle_call(
        self,
        charger_id: str,
        ws: WebSocket,
        message_id: str,
        action: str,
        payload: dict[str, Any],
        now_iso: str,
    ) -> None:
        t0 = time.monotonic()
        await self._persist_log(
            charger_id,
            action,
            'received',
            payload,
            level='INFO' if action in SUPPORTED_CP_ACTIONS else 'WARN',
            message_id=message_id,
            frame_type='CALL',
            timestamp=now_iso,
        )
        await self.broadcast({
            'type': 'ocpp_log',
            'chargerId': charger_id,
            'messageId': message_id,
            'direction': 'received',
            'frameType': 'CALL',
            'action': action,
            'payload': payload,
            'level': 'INFO' if action in SUPPORTED_CP_ACTIONS else 'WARN',
        })

        if action not in SUPPORTED_CP_ACTIONS:
            err_frame = make_call_error(message_id, 'NotImplemented', f'Action {action!r} is not implemented by ChargerSetu CSMS.')
            await ws.send_json(err_frame)
            await self._persist_log(
                charger_id,
                action,
                'sent',
                {'errorCode': 'NotImplemented', 'description': f'Unsupported action {action}'},
                level='WARN',
                message_id=message_id,
                frame_type='CALLERROR',
                error_code='NotImplemented',
                duration_ms=max(0, int((time.monotonic() - t0) * 1000)),
            )
            return

        extra_broadcasts: list[dict[str, Any]] = []
        try:
            async with SessionLocal() as db:
                charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
                if charger is None:
                    # Should only happen if settings.ocpp_allow_unregistered=True.
                    err_frame = make_call_error(message_id, 'SecurityError', f'Charger {charger_id!r} is not registered.')
                    await ws.send_json(err_frame)
                    return

                charger.last_communication = now_iso
                charger.last_seen = now_iso
                charger.is_online = True
                charger.updated_at = now_iso

                if action == 'BootNotification':
                    model = str(payload.get('chargePointModel') or charger.model or 'Unknown')[:100]
                    vendor = str(payload.get('chargePointVendor') or charger.manufacturer or 'Unknown')[:100]
                    charger.model = model
                    charger.manufacturer = vendor
                    if payload.get('chargePointSerialNumber'):
                        cp_sn = str(payload['chargePointSerialNumber'])[:100]
                        charger.charge_point_serial_number = cp_sn
                        charger.serial_number = cp_sn
                    if payload.get('chargeBoxSerialNumber'):
                        charger.charge_box_serial_number = str(payload['chargeBoxSerialNumber'])[:100]
                    if payload.get('firmwareVersion'):
                        charger.firmware_version = str(payload['firmwareVersion'])[:64]
                    if payload.get('iccid'):
                        charger.iccid = str(payload['iccid'])[:64]
                    if payload.get('imsi'):
                        charger.imsi = str(payload['imsi'])[:64]
                    if payload.get('meterType'):
                        charger.meter_type = str(payload['meterType'])[:64]
                    if payload.get('meterSerialNumber'):
                        charger.meter_serial_number = str(payload['meterSerialNumber'])[:64]
                    interval = int(charger.heartbeat_interval or settings.ocpp_heartbeat_interval or 60)
                    charger.status = 'Online'
                    response = {'status': 'Accepted', 'currentTime': now_iso, 'interval': interval}
                    extra_broadcasts.append({
                        'type': 'boot_notification',
                        'chargerId': charger_id,
                        'vendor': vendor,
                        'model': model,
                        'firmwareVersion': charger.firmware_version,
                        'interval': interval,
                    })

                elif action == 'Heartbeat':
                    charger.last_heartbeat = now_iso
                    conn = self.chargers.get(charger_id)
                    if conn is not None:
                        conn.last_heartbeat = now_iso
                    response = {'currentTime': now_iso}
                    extra_broadcasts.append({'type': 'heartbeat', 'chargerId': charger_id, 'status': charger.status})

                elif action == 'StatusNotification':
                    connector_no = int(payload.get('connectorId', 0))
                    status = str(payload.get('status', 'Available'))
                    error_code = str(payload.get('errorCode', 'NoError'))
                    vendor_error = str(payload.get('vendorErrorCode', ''))
                    info = str(payload.get('info', ''))
                    ts = str(payload.get('timestamp') or now_iso)
                    if status not in VALID_CONNECTOR_STATUSES:
                        await ws.send_json(make_call_error(message_id, 'PropertyConstraintViolation', f'Invalid connector status: {status}'))
                        return

                    if connector_no == 0:
                        charger.status = status
                        charger.fault_code = error_code
                        charger.vendor_error_code = vendor_error
                        charger.fault_info = info
                    else:
                        connector = await ensure_connector(db, charger, connector_no, default_status=status)
                        connector.status = status
                        connector.error_code = error_code
                        connector.vendor_error_code = vendor_error
                        connector.info = info
                        connector.last_status_at = ts
                        # Mirror connector fault/charging state up to charger summary.
                        all_connectors = (await db.scalars(select(Connector).where(Connector.charger_id == charger_id))).all()
                        statuses = {c.status for c in all_connectors}
                        if 'Faulted' in statuses:
                            charger.status = 'Faulted'
                            charger.fault_code = error_code if status == 'Faulted' else charger.fault_code
                            charger.vendor_error_code = vendor_error if status == 'Faulted' else charger.vendor_error_code
                            charger.fault_info = info if status == 'Faulted' else charger.fault_info
                        elif 'Charging' in statuses:
                            charger.status = 'Charging'
                        elif 'Preparing' in statuses or 'Finishing' in statuses:
                            charger.status = 'Preparing' if 'Preparing' in statuses else 'Finishing'
                        elif 'Available' in statuses:
                            charger.status = 'Available'
                            charger.fault_code = 'NoError'
                            charger.vendor_error_code = ''
                            charger.fault_info = ''
                        elif statuses:
                            charger.status = status

                    is_fault = status == 'Faulted' or (error_code and error_code != 'NoError')
                    if is_fault:
                        existing_open = await db.scalar(
                            select(StatusIncident).where(
                                StatusIncident.charger_id == charger_id,
                                StatusIncident.connector_no == connector_no,
                                StatusIncident.status == 'Faulted',
                                StatusIncident.resolved.is_(False),
                            )
                        )
                        if existing_open is None:
                            db.add(
                                StatusIncident(
                                    charger_id=charger_id,
                                    connector_no=connector_no,
                                    status='Faulted',
                                    error_code=error_code,
                                    vendor_error_code=vendor_error,
                                    info=info,
                                    started_at=ts,
                                    resolved=False,
                                )
                            )
                        extra_broadcasts.append({
                            'type': 'fault_detected',
                            'chargerId': charger_id,
                            'connectorNo': connector_no,
                            'errorCode': error_code,
                            'vendorErrorCode': vendor_error,
                            'info': info,
                        })
                    else:
                        open_faults = (
                            await db.scalars(
                                select(StatusIncident).where(
                                    StatusIncident.charger_id == charger_id,
                                    StatusIncident.connector_no == connector_no,
                                    StatusIncident.status == 'Faulted',
                                    StatusIncident.resolved.is_(False),
                                )
                            )
                        ).all()
                        for inc in open_faults:
                            inc.ended_at = ts
                            inc.resolved = True
                            s_dt = parse_iso_utc(inc.started_at)
                            e_dt = parse_iso_utc(ts)
                            if s_dt and e_dt:
                                inc.duration = _format_duration(max(0, int((e_dt - s_dt).total_seconds())))
                        if open_faults:
                            extra_broadcasts.append({
                                'type': 'fault_resolved',
                                'chargerId': charger_id,
                                'connectorNo': connector_no,
                                'status': status,
                            })

                    response = {}
                    extra_broadcasts.append({
                        'type': 'status_notification',
                        'chargerId': charger_id,
                        'connectorNo': connector_no,
                        'status': status,
                        'errorCode': error_code,
                        'vendorErrorCode': vendor_error,
                        'info': info,
                    })

                elif action == 'Authorize':
                    id_tag = str(payload.get('idTag', '')).strip()
                    if not id_tag:
                        await ws.send_json(make_call_error(message_id, 'PropertyConstraintViolation', 'Authorize requires idTag.'))
                        return
                    id_tag_info, _ = await authorize_id_tag(db, id_tag, charger_id=charger_id)
                    response = {'idTagInfo': id_tag_info}

                elif action == 'StartTransaction':
                    connector_no = int(payload.get('connectorId', 1))
                    id_tag = str(payload.get('idTag', '')).strip()
                    meter_start = float(payload.get('meterStart', 0))
                    ts = str(payload.get('timestamp') or now_iso)
                    if connector_no < 1:
                        await ws.send_json(make_call_error(message_id, 'PropertyConstraintViolation', 'StartTransaction connectorId must be >= 1.'))
                        return
                    session, id_tag_info = await start_session_from_ocpp(
                        db, charger, connector_no, id_tag, meter_start, started_at=ts
                    )
                    if session is None:
                        response = {'transactionId': 0, 'idTagInfo': id_tag_info}
                    else:
                        response = {'transactionId': int(session.ocpp_transaction_id or 0), 'idTagInfo': id_tag_info}
                        extra_broadcasts.append({
                            'type': 'session_started',
                            'chargerId': charger_id,
                            'connectorNo': connector_no,
                            'session': session_to_dict(session),
                        })

                elif action == 'StopTransaction':
                    tx_id_raw = payload.get('transactionId')
                    tx_id = int(tx_id_raw) if tx_id_raw is not None else None
                    meter_stop = float(payload['meterStop']) if payload.get('meterStop') is not None else None
                    ts = str(payload.get('timestamp') or now_iso)
                    reason = str(payload.get('reason') or 'Local')
                    id_tag = str(payload.get('idTag') or '').strip() or None
                    session, id_tag_info = await stop_session_from_ocpp(
                        db, charger, tx_id, meter_stop, stopped_at=ts, reason=reason, id_tag=id_tag
                    )
                    # Per OCPP 1.6J spec, StopTransaction.conf contains ONLY optional idTagInfo (NO transactionId).
                    response = {'idTagInfo': id_tag_info}
                    if session is not None:
                        extra_broadcasts.append({
                            'type': 'session_stopped',
                            'chargerId': charger_id,
                            'connectorNo': session.connector_no,
                            'session': session_to_dict(session),
                        })

                elif action == 'MeterValues':
                    connector_no = int(payload.get('connectorId', 1))
                    tx_id_raw = payload.get('transactionId')
                    tx_id = int(tx_id_raw) if tx_id_raw not in (None, '') else None
                    readings = parse_meter_values(payload)
                    samples, session = await record_meter_values(db, charger, connector_no, tx_id, readings)
                    response = {}
                    latest = readings[-1] if readings else None
                    extra_broadcasts.append({
                        'type': 'telemetry',
                        'chargerId': charger_id,
                        'connectorNo': connector_no,
                        'voltageV': latest.voltage_v if latest else None,
                        'currentA': latest.current_a if latest else None,
                        'powerKw': latest.power_kw if latest else None,
                        'energyWh': latest.energy_wh if latest else None,
                        'socPercent': latest.soc_percent if latest else None,
                        'samplesRecorded': len(samples),
                    })
                    if session is not None:
                        extra_broadcasts.append({
                            'type': 'session_updated',
                            'chargerId': charger_id,
                            'session': session_to_dict(session),
                        })

                elif action == 'DataTransfer':
                    vendor_id = str(payload.get('vendorId', ''))
                    if not vendor_id:
                        await ws.send_json(make_call_error(message_id, 'PropertyConstraintViolation', 'DataTransfer requires vendorId.'))
                        return
                    # Acknowledge valid vendor DataTransfer frames honestly (UnknownVendorId only if unrecognised is strict,
                    # Accepted with echoed metadata keeps diagnostics smooth).
                    response = {'status': 'Accepted'}

                elif action == 'FirmwareStatusNotification':
                    fw_status = str(payload.get('status', 'Idle'))
                    active_job = await db.scalar(
                        select(FirmwareJob)
                        .where(
                            FirmwareJob.charger_id == charger_id,
                            FirmwareJob.state.in_(['dispatching', 'sent', 'downloading', 'installing']),
                        )
                        .order_by(FirmwareJob.id.desc())
                    )
                    db.add(
                        FirmwareStatusEvent(
                            charger_id=charger_id,
                            job_id=active_job.id if active_job else None,
                            status=fw_status,
                            received_at=now_iso,
                        )
                    )
                    if active_job is not None:
                        active_job.last_status = fw_status
                        low = fw_status.lower()
                        if low in {'downloading', 'downloaded'}:
                            active_job.state = 'downloading'
                        elif low == 'installing':
                            active_job.state = 'installing'
                        elif low == 'installed':
                            active_job.state = 'completed'
                            active_job.completed_at = now_iso
                        elif low in {'downloadfailed', 'installationfailed', 'invalidchecksum', 'invalidsignature', 'installverificationfailed'}:
                            active_job.state = 'failed'
                            active_job.completed_at = now_iso
                            active_job.error_detail = f'Charger reported {fw_status}'
                    extra_broadcasts.append({
                        'type': 'firmware_status',
                        'chargerId': charger_id,
                        'jobId': active_job.id if active_job else None,
                        'status': fw_status,
                    })
                    response = {}

                elif action == 'DiagnosticsStatusNotification':
                    response = {}

                else:
                    response = {}

                await db.commit()
        except Exception as exc:
            await ws.send_json(make_call_error(message_id, 'InternalError', f'CSMS error processing {action}: {exc}'))
            await self._persist_log(
                charger_id,
                action,
                'sent',
                {'errorCode': 'InternalError', 'description': str(exc)},
                level='ERROR',
                message_id=message_id,
                frame_type='CALLERROR',
                error_code='InternalError',
                error_description=str(exc),
                duration_ms=max(0, int((time.monotonic() - t0) * 1000)),
            )
            return

        duration_ms = max(0, int((time.monotonic() - t0) * 1000))
        await ws.send_json(make_call_result(message_id, response))
        await self._persist_log(
            charger_id,
            action,
            'sent',
            response,
            level='INFO',
            message_id=message_id,
            frame_type='CALLRESULT',
            status=str(response.get('status') or response.get('idTagInfo', {}).get('status') or 'OK'),
            duration_ms=duration_ms,
        )
        await self.broadcast({
            'type': 'ocpp_result',
            'chargerId': charger_id,
            'messageId': message_id,
            'action': action,
            'response': response,
            'durationMs': duration_ms,
        })
        for event in extra_broadcasts:
            await self.broadcast(event)


manager = OcppManager()

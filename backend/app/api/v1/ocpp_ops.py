import json
from secrets import token_hex
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import Charger, ChargerCapability, ChargingSession, OcppCommandRecord, OcppLog
from ...models.auth import UserAccount
from ...ocpp.manager import manager
from ...ocpp.protocol import utc_now_iso
from ...schemas import (
    ChangeAvailabilityRequest,
    ChangeConfigurationRequest,
    GetConfigurationRequest,
    OcppCommand,
    RemoteStartRequest,
    RemoteStopRequest,
    ResetRequest,
    TriggerMessageRequest,
    UnlockConnectorRequest,
)
from ...services.session_service import get_charger_tariff

router = APIRouter(prefix='/ocpp', tags=['ocpp'])


def _command_response(charger_id: str, action: str, payload: dict, result: dict) -> dict:
    return {
        'charger_id': charger_id,
        'action': action,
        'request': payload,
        'response': result,
        'status': result.get('status', 'Unknown'),
        'message_id': result.get('messageId', ''),
        'confirmed': bool(result.get('confirmed', False)),
        'duration_ms': result.get('durationMs'),
        'error_code': result.get('errorCode', ''),
        'detail': result.get('detail', result.get('description', '')),
        'live': charger_id in manager.chargers,
    }


@router.get('/connected')
async def list_connected_chargers(
    _=Depends(require_permission('ocpp.operate', 'chargers.manage', 'analytics.read')),
):
    return manager.list_connected()


@router.get('/logs')
async def list_ocpp_logs(
    charger_id: str | None = None,
    action: str | None = None,
    direction: str | None = None,
    level: str | None = None,
    search: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('ocpp.operate', 'chargers.manage', 'analytics.read')),
):
    q = select(OcppLog).order_by(OcppLog.id.desc())
    if charger_id:
        q = q.where(OcppLog.charger_id == charger_id)
    if action:
        q = q.where(OcppLog.action == action)
    if direction:
        q = q.where(OcppLog.direction == direction)
    if level:
        q = q.where(OcppLog.level == level.upper())
    if search:
        like = f'%{search.strip()}%'
        q = q.where((OcppLog.message.ilike(like)) | (OcppLog.action.ilike(like)) | (OcppLog.message_id.ilike(like)))
    rows = (await db.scalars(q.limit(limit))).all()
    return [
        {
            'id': x.id,
            'charger_id': x.charger_id,
            'timestamp': x.timestamp,
            'time': x.timestamp,
            'level': x.level,
            'action': x.action,
            'direction': x.direction,
            'message_id': x.message_id,
            'frame_type': x.frame_type,
            'status': x.status,
            'error_code': x.error_code,
            'error_description': x.error_description,
            'duration_ms': x.duration_ms,
            'message': x.message,
        }
        for x in rows
    ]


@router.get('/commands')
async def list_ocpp_commands(
    charger_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('ocpp.operate', 'chargers.manage')),
):
    q = select(OcppCommandRecord).order_by(OcppCommandRecord.id.desc())
    if charger_id:
        q = q.where(OcppCommandRecord.charger_id == charger_id)
    if status:
        q = q.where(OcppCommandRecord.status == status)
    rows = (await db.scalars(q.limit(limit))).all()
    return [
        {
            'id': r.id,
            'message_id': r.message_id,
            'charger_id': r.charger_id,
            'action': r.action,
            'request': r.request_json,
            'status': r.status,
            'response': r.response_json,
            'error_code': r.error_code,
            'error_description': r.error_description,
            'initiated_by': r.initiated_by,
            'created_at': r.created_at,
            'responded_at': r.responded_at,
            'duration_ms': r.duration_ms,
        }
        for r in rows
    ]


@router.post('/execute')
async def execute_command(
    command: OcppCommand,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == command.charger_id))
    if not charger:
        raise HTTPException(404, f'Charger {command.charger_id} not found.')
    cap = await db.scalar(select(ChargerCapability).where(ChargerCapability.charger_id == command.charger_id))
    if cap is not None:
        if command.action in {'SetChargingProfile', 'ClearChargingProfile', 'GetCompositeSchedule'} and not cap.smart_charging_supported:
            raise HTTPException(409, f'Charger {command.charger_id} capability profile does not support Smart Charging ({command.action}).')
        if command.action == 'UpdateFirmware' and not cap.firmware_update_supported:
            raise HTTPException(409, f'Charger {command.charger_id} capability profile does not support UpdateFirmware.')
        supported = json.loads(cap.supported_actions_json or '[]') if cap.supported_actions_json else []
        if supported and command.action not in supported:
            raise HTTPException(409, f'Action {command.action} is not listed in {command.charger_id} supported actions.')
    result = await manager.send_command(
        command.charger_id,
        command.action,
        command.payload,
        timeout=command.timeout,
        initiated_by=user.username,
    )
    return _command_response(command.charger_id, command.action, command.payload, result)


@router.post('/chargers/{charger_id}/remote-start')
async def remote_start(
    charger_id: str,
    body: RemoteStartRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    charger = await db.scalar(select(Charger).where(Charger.charger_id == charger_id))
    if not charger:
        raise HTTPException(404, 'Charger not found')
    connector_no = body.connector_id or 1
    tariff = await get_charger_tariff(db, charger)
    # Create a pending session in 'Starting' state so Authorize/StartTransaction correlate properly.
    # It will ONLY transition to 'Charging' when the charger sends StartTransaction.
    session = ChargingSession(
        transaction_id=f'RS-{token_hex(4).upper()}',
        charger_id=charger.charger_id,
        connector_no=connector_no,
        station_id=charger.station_id,
        id_tag=body.id_tag.strip(),
        tariff_id=tariff.id if tariff else None,
        tariff_rate_inr_per_kwh=float(tariff.selling_price) if tariff else 0.0,
        session_type='RemoteStart',
        started_at=utc_now_iso(),
        status='Starting',
        end_reason='',
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)

    payload = {'idTag': body.id_tag.strip(), 'connectorId': connector_no}
    result = await manager.send_command(
        charger_id,
        'RemoteStartTransaction',
        payload,
        timeout=body.timeout,
        initiated_by=user.username,
    )
    if result.get('status') != 'Accepted' or not result.get('confirmed'):
        session.status = 'RemoteStartFailed'
        session.end_reason = str(result.get('status', 'Failed'))
        session.ended_at = utc_now_iso()
        await db.commit()
    return {**_command_response(charger_id, 'RemoteStartTransaction', payload, result), 'session_id': session.transaction_id}


@router.post('/chargers/{charger_id}/remote-stop')
async def remote_stop(
    charger_id: str,
    body: RemoteStopRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload = {'transactionId': body.transaction_id}
    result = await manager.send_command(
        charger_id, 'RemoteStopTransaction', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'RemoteStopTransaction', payload, result)


@router.post('/chargers/{charger_id}/reset')
async def reset_charger(
    charger_id: str,
    body: ResetRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload = {'type': body.type}
    result = await manager.send_command(
        charger_id, 'Reset', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'Reset', payload, result)


@router.post('/chargers/{charger_id}/unlock-connector')
async def unlock_connector(
    charger_id: str,
    body: UnlockConnectorRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload = {'connectorId': body.connector_id}
    result = await manager.send_command(
        charger_id, 'UnlockConnector', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'UnlockConnector', payload, result)


@router.post('/chargers/{charger_id}/change-availability')
async def change_availability(
    charger_id: str,
    body: ChangeAvailabilityRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload = {'connectorId': body.connector_id, 'type': body.type}
    result = await manager.send_command(
        charger_id, 'ChangeAvailability', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'ChangeAvailability', payload, result)


@router.post('/chargers/{charger_id}/get-configuration')
async def get_configuration(
    charger_id: str,
    body: GetConfigurationRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload = {'key': body.keys} if body.keys else {}
    result = await manager.send_command(
        charger_id, 'GetConfiguration', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'GetConfiguration', payload, result)


@router.post('/chargers/{charger_id}/change-configuration')
async def change_configuration(
    charger_id: str,
    body: ChangeConfigurationRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload = {'key': body.key, 'value': body.value}
    result = await manager.send_command(
        charger_id, 'ChangeConfiguration', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'ChangeConfiguration', payload, result)


@router.post('/chargers/{charger_id}/trigger-message')
async def trigger_message(
    charger_id: str,
    body: TriggerMessageRequest,
    db: AsyncSession = Depends(get_db),
    user: UserAccount = Depends(require_permission('ocpp.operate')),
):
    if not await db.scalar(select(Charger.id).where(Charger.charger_id == charger_id)):
        raise HTTPException(404, 'Charger not found')
    payload: dict = {'requestedMessage': body.requested_message}
    if body.connector_id is not None:
        payload['connectorId'] = body.connector_id
    result = await manager.send_command(
        charger_id, 'TriggerMessage', payload, timeout=body.timeout, initiated_by=user.username
    )
    return _command_response(charger_id, 'TriggerMessage', payload, result)

"""RFID authorization and token validation service."""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.session import ChargingSession, RfidUser
from ..ocpp.protocol import parse_iso_utc


def _is_expired(expiry_date: str | None) -> bool:
    if not expiry_date:
        return False
    raw = expiry_date.strip()
    if not raw:
        return False
    dt = parse_iso_utc(raw)
    if dt is None and len(raw) == 10:
        try:
            dt = datetime.fromisoformat(raw + 'T23:59:59+00:00')
        except ValueError:
            return False
    if dt is None:
        return False
    return dt <= datetime.now(timezone.utc)


async def find_rfid_by_tag(db: AsyncSession, id_tag: str) -> RfidUser | None:
    cleaned = id_tag.strip()
    if not cleaned:
        return None
    user = await db.scalar(select(RfidUser).where(func.lower(RfidUser.tag) == cleaned.lower()))
    return user


async def authorize_id_tag(
    db: AsyncSession,
    id_tag: str,
    charger_id: str | None = None,
) -> tuple[dict, RfidUser | None]:
    """Validate an OCPP idTag against registered RFID users and pending remote-start sessions.

    Returns (idTagInfo dict per OCPP 1.6J, RfidUser | None).
    """
    cleaned = (id_tag or '').strip()
    if not cleaned:
        return {'status': 'Invalid'}, None

    user = await find_rfid_by_tag(db, cleaned)
    if user is not None:
        status_lower = (user.status or '').strip().lower()
        if status_lower == 'blocked':
            return {'status': 'Blocked'}, user
        if status_lower == 'expired' or _is_expired(user.expiry_date):
            if status_lower != 'expired':
                user.status = 'Expired'
                await db.flush()
            return {'status': 'Expired'}, user
        if status_lower != 'active':
            return {'status': 'Invalid'}, user
        info: dict = {'status': 'Accepted'}
        if user.parent_id_tag:
            info['parentIdTag'] = user.parent_id_tag
        if user.expiry_date:
            parsed = parse_iso_utc(user.expiry_date)
            if parsed is not None:
                info['expiryDate'] = parsed.isoformat().replace('+00:00', 'Z')
        return info, user

    # Allow idTag belonging to a pending CSMS-initiated RemoteStartTransaction on this charger.
    if charger_id:
        pending_session = await db.scalar(
            select(ChargingSession)
            .where(
                ChargingSession.charger_id == charger_id,
                ChargingSession.id_tag == cleaned,
                ChargingSession.status.in_(['Starting', 'Authorized', 'PendingStart']),
            )
            .order_by(ChargingSession.id.desc())
        )
        if pending_session is not None:
            return {'status': 'Accepted'}, None

    return {'status': 'Invalid'}, None

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import ChargingSession, RfidUser
from ...ocpp.protocol import utc_now_iso
from ...schemas import RfidAuthorizeRequest, RfidBlockRequest, RfidCreate, RfidUpdate
from ...services.rfid_service import authorize_id_tag
from ...services.session_service import session_to_dict

router = APIRouter(prefix='/rfid', tags=['rfid'])


def _rfid_dict(u: RfidUser) -> dict:
    return {
        'id': u.id,
        'name': u.name,
        'tag': u.tag,
        'parent_id_tag': u.parent_id_tag,
        'customer_ref': u.customer_ref,
        'type': u.user_type,
        'user_type': u.user_type,
        'phone': u.phone,
        'email': u.email,
        'company': u.company,
        'status': u.status,
        'blocked_reason': u.blocked_reason,
        'expiry_date': u.expiry_date,
        'outstanding': round(float(u.outstanding or 0), 2),
        'sessions': int(u.sessions_count or 0),
        'sessions_count': int(u.sessions_count or 0),
        'total_energy_kwh': round(float(u.total_energy_kwh or 0), 3),
        'last_used_at': u.last_used_at,
        'created_at': u.created_at,
        'updated_at': u.updated_at,
    }


@router.get('')
async def list_users(
    status: str | None = None,
    search: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage', 'ocpp.operate')),
):
    q = select(RfidUser).order_by(RfidUser.id.desc())
    if status:
        q = q.where(RfidUser.status == status)
    if search:
        like = f'%{search.strip()}%'
        q = q.where(
            (RfidUser.name.ilike(like))
            | (RfidUser.tag.ilike(like))
            | (RfidUser.customer_ref.ilike(like))
            | (RfidUser.phone.ilike(like))
        )
    rows = (await db.scalars(q)).all()
    return [_rfid_dict(u) for u in rows]


@router.post('', status_code=201)
async def create_user(
    payload: RfidCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    cleaned_tag = payload.tag.strip()
    existing = await db.scalar(select(RfidUser).where(func.lower(RfidUser.tag) == cleaned_tag.lower()))
    if existing:
        raise HTTPException(409, f'RFID tag {cleaned_tag!r} is already registered.')
    now = utc_now_iso()
    user = RfidUser(
        name=payload.name.strip(),
        tag=cleaned_tag,
        parent_id_tag=payload.parent_id_tag.strip(),
        customer_ref=payload.customer_ref.strip(),
        user_type=payload.user_type.strip() or 'Individual',
        phone=payload.phone.strip(),
        email=payload.email.strip(),
        company=payload.company.strip(),
        status=payload.status,
        expiry_date=payload.expiry_date.strip(),
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return _rfid_dict(user)


@router.get('/{user_id}')
async def get_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage', 'ocpp.operate')),
):
    user = await db.get(RfidUser, user_id)
    if not user:
        raise HTTPException(404, 'RFID user not found')
    return _rfid_dict(user)


@router.put('/{user_id}')
async def update_user(
    user_id: int,
    payload: RfidUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    user = await db.get(RfidUser, user_id)
    if not user:
        raise HTTPException(404, 'RFID user not found')
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value.strip() if isinstance(value, str) else value)
    user.updated_at = utc_now_iso()
    await db.commit()
    await db.refresh(user)
    return _rfid_dict(user)


@router.post('/{user_id}/block')
async def block_user(
    user_id: int,
    payload: RfidBlockRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    user = await db.get(RfidUser, user_id)
    if not user:
        raise HTTPException(404, 'RFID user not found')
    user.status = 'Blocked'
    user.blocked_reason = payload.reason.strip()
    user.updated_at = utc_now_iso()
    await db.commit()
    await db.refresh(user)
    return _rfid_dict(user)


@router.post('/{user_id}/unblock')
async def unblock_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    user = await db.get(RfidUser, user_id)
    if not user:
        raise HTTPException(404, 'RFID user not found')
    user.status = 'Active'
    user.blocked_reason = ''
    user.updated_at = utc_now_iso()
    await db.commit()
    await db.refresh(user)
    return _rfid_dict(user)


@router.post('/authorize')
async def test_authorize(
    payload: RfidAuthorizeRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'ocpp.operate', 'chargers.manage')),
):
    info, user = await authorize_id_tag(db, payload.id_tag, charger_id=payload.charger_id)
    return {
        'id_tag': payload.id_tag,
        'idTagInfo': info,
        'authorized': info.get('status') == 'Accepted',
        'rfid_user': _rfid_dict(user) if user else None,
    }


@router.get('/{user_id}/transactions')
async def user_transactions(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    user = await db.get(RfidUser, user_id)
    if not user:
        raise HTTPException(404, 'RFID user not found')
    rows = (
        await db.scalars(
            select(ChargingSession)
            .where((ChargingSession.rfid_user_id == user.id) | (func.lower(ChargingSession.id_tag) == user.tag.lower()))
            .order_by(ChargingSession.id.desc())
            .limit(200)
        )
    ).all()
    return [session_to_dict(s) for s in rows]


@router.delete('/{user_id}', status_code=204)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('sessions.read', 'chargers.manage')),
):
    user = await db.get(RfidUser, user_id)
    if not user:
        raise HTTPException(404, 'RFID user not found')
    await db.delete(user)
    await db.commit()

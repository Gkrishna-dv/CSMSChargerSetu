import json
from fastapi import Depends, HTTPException

from ..api.v1.auth import session_context
from ..models.auth import UserAccount

ALL_PERMISSIONS = (
    'analytics.read',
    'partners.manage',
    'stations.manage',
    'chargers.manage',
    'ocpp.operate',
    'sessions.read',
    'tariffs.manage',
    'tickets.manage',
    'whatsapp.send',
    'wallets.read',
    'team.manage',
    'settings.manage',
)


def parse_permissions(user: UserAccount) -> list[str]:
    if user.role == 'admin':
        return list(ALL_PERMISSIONS)
    raw = getattr(user, 'permissions_json', '[]') or '[]'
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(p) for p in parsed if isinstance(p, str)]
    except Exception:
        pass
    return []


async def require_authenticated(context: dict = Depends(session_context)) -> UserAccount:
    return context['user']


async def require_admin(user: UserAccount = Depends(require_authenticated)) -> UserAccount:
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail='Administrator access is required.')
    return user


def require_permission(*permission_keys: str):
    """Require an admin or an employee holding at least one of the listed permission keys."""
    async def _dependency(user: UserAccount = Depends(require_authenticated)) -> UserAccount:
        if user.role == 'admin':
            return user
        granted = set(parse_permissions(user))
        if not any(key in granted for key in permission_keys):
            raise HTTPException(
                status_code=403,
                detail=f'Missing required permission ({", ".join(permission_keys)}).',
            )
        return user
    return _dependency

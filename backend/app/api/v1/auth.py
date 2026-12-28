from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from pwdlib import PasswordHash
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import settings
from ...core.database import get_db
from ...models.auth import AuthLoginThrottle, AuthSession, AuthWebSocketTicket, UserAccount

router = APIRouter(prefix='/auth', tags=['authentication'])
password_hasher = PasswordHash.recommended()
dummy_password_hash = password_hasher.hash('not-a-real-password-used-for-timing-only')
SESSION_COOKIE = 'chargerset_session'
SESSION_HOURS = 12
SETUP_FAILURE_LIMIT = 5
SETUP_WINDOW = timedelta(minutes=15)
WS_TICKET_LIFETIME = timedelta(minutes=1)
EXAMPLE_SETUP_TOKEN = 'replace-with-a-long-random-one-time-code'


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def digest(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def setup_token_configured(value: str) -> bool:
    return len(value) >= 12 and value != EXAMPLE_SETUP_TOKEN


def normalized_username(value: str) -> str:
    return value.strip().lower()


def validate_username(value: str) -> str:
    value = normalized_username(value)
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{2,39}', value):
        raise ValueError('Use 3–40 characters: letters, numbers, dots, underscores, or hyphens.')
    return value


def _user_permissions(user: UserAccount) -> list[str]:
    if user.role == 'admin':
        return [
            'analytics.read', 'partners.manage', 'stations.manage', 'chargers.manage',
            'ocpp.operate', 'sessions.read', 'tariffs.manage', 'tickets.manage',
            'whatsapp.send', 'wallets.read', 'team.manage', 'settings.manage',
        ]
    try:
        parsed = json.loads(user.permissions_json or '[]')
        return [str(p) for p in parsed if isinstance(p, str)] if isinstance(parsed, list) else []
    except Exception:
        return []


def account_json(user: UserAccount) -> dict:
    return {
        'id': user.id,
        'username': user.username,
        'full_name': user.full_name,
        'role': user.role,
        'is_active': user.is_active,
        'permissions': _user_permissions(user),
    }


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=12, max_length=256)

    @field_validator('username')
    @classmethod
    def clean_username(cls, value: str) -> str:
        return validate_username(value)


class FirstAdminSetup(Credentials):
    full_name: str = Field(min_length=2, max_length=120)
    setup_code: str = Field(min_length=12, max_length=16384)

    @field_validator('full_name')
    @classmethod
    def clean_name(cls, value: str) -> str:
        return value.strip()


class EmployeePatch(BaseModel):
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    username: str | None = Field(default=None, min_length=3, max_length=40)
    password: str | None = Field(default=None, min_length=12, max_length=256)
    permissions: list[str] | None = None

    @field_validator('username')
    @classmethod
    def clean_optional_username(cls, value: str | None) -> str | None:
        return validate_username(value) if value is not None else None


class SelfAccountPatch(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=40)
    password: str | None = Field(default=None, min_length=12, max_length=256)

    @field_validator('username')
    @classmethod
    def clean_optional_username(cls, value: str | None) -> str | None:
        return validate_username(value) if value is not None else None


class EmployeeCreate(Credentials):
    full_name: str = Field(min_length=2, max_length=120)
    permissions: list[str] = Field(default_factory=list)

    @field_validator('full_name')
    @classmethod
    def clean_name(cls, value: str) -> str:
        return value.strip()


async def first_admin_exists(db: AsyncSession) -> bool:
    result = await db.scalar(select(UserAccount.id).where(UserAccount.initial_admin_claim == 'claimed').limit(1))
    return result is not None


async def create_session(user: UserAccount, response: Response, db: AsyncSession) -> dict:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    expires_at = utcnow() + timedelta(hours=SESSION_HOURS)
    db.add(AuthSession(token_hash=digest(raw_token), csrf_token=csrf_token, user_id=user.id, expires_at=expires_at))
    await db.commit()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        max_age=SESSION_HOURS * 60 * 60,
        expires=expires_at,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path='/',
    )
    return {'user': account_json(user), 'csrf_token': csrf_token}


async def session_context(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        raise HTTPException(status_code=401, detail='Please sign in.')
    session = await db.get(AuthSession, digest(raw_token))
    if not session or aware(session.expires_at) <= utcnow():
        if session:
            await db.delete(session)
            await db.commit()
        raise HTTPException(status_code=401, detail='Your session has expired. Please sign in again.')
    user = await db.get(UserAccount, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail='This account is inactive.')
    if request.method.upper() not in {'GET', 'HEAD', 'OPTIONS'}:
        supplied = request.headers.get('X-CSRF-Token', '')
        if not supplied or not hmac.compare_digest(supplied, session.csrf_token):
            raise HTTPException(status_code=403, detail='Security token missing or invalid. Refresh and try again.')
    return {'user': user, 'session': session}


async def require_authenticated(context: dict = Depends(session_context)) -> UserAccount:
    return context['user']


async def require_admin(user: UserAccount = Depends(require_authenticated)) -> UserAccount:
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail='Administrator access is required.')
    return user


@router.get('/status')
async def auth_status(db: AsyncSession = Depends(get_db)) -> dict:
    setup_required = not await first_admin_exists(db)
    setup_available = setup_token_configured(settings.initial_admin_setup_token)
    return {'setup_required': setup_required, 'setup_available': setup_available}


@router.post('/setup', status_code=status.HTTP_201_CREATED)
async def setup_first_admin(payload: FirstAdminSetup, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    if await first_admin_exists(db):
        raise HTTPException(status_code=409, detail='The first administrator has already been created.')
    expected = settings.initial_admin_setup_token
    if not setup_token_configured(expected):
        raise HTTPException(status_code=503, detail='First-admin setup is not configured. Ask the project owner to add the protected setup code.')

    ip = request.client.host if request.client else 'unknown'
    throttle_key = digest(f'setup|{ip}')
    now = utcnow()
    throttle = await db.get(AuthLoginThrottle, throttle_key)
    if throttle and throttle.blocked_until and aware(throttle.blocked_until) > now:
        raise HTTPException(status_code=429, detail='Too many failed setup attempts. Try again in 15 minutes.')
    if throttle and now - aware(throttle.window_started_at) > SETUP_WINDOW:
        throttle.failures = 0
        throttle.window_started_at = now
        throttle.blocked_until = None

    if not hmac.compare_digest(payload.setup_code, expected):
        if not throttle:
            throttle = AuthLoginThrottle(key=throttle_key, failures=0, window_started_at=now)
            db.add(throttle)
        throttle.failures += 1
        if throttle.failures >= SETUP_FAILURE_LIMIT:
            throttle.blocked_until = now + SETUP_WINDOW
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
        raise HTTPException(status_code=403, detail='The one-time setup code is incorrect.')

    if throttle:
        await db.delete(throttle)

    user = UserAccount(
        username=payload.username,
        full_name=payload.full_name.strip(),
        password_hash=password_hasher.hash(payload.password),
        role='admin',
        is_active=True,
        initial_admin_claim='claimed',
    )
    db.add(user)
    try:
        await db.flush()
        await db.refresh(user)
        result = await create_session(user, response, db)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail='An administrator has already been set up or that username is already taken.') from exc
    return result


@router.post('/login')
async def login(payload: Credentials, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    username = payload.username
    ip = request.client.host if request.client else 'unknown'
    throttle_key = digest(f'{ip}|{username}')
    now = utcnow()
    throttle = await db.get(AuthLoginThrottle, throttle_key)
    if throttle and throttle.blocked_until and aware(throttle.blocked_until) > now:
        raise HTTPException(status_code=429, detail='Too many failed sign-in attempts. Try again in 15 minutes.')
    if throttle and now - aware(throttle.window_started_at) > timedelta(minutes=15):
        throttle.failures = 0
        throttle.window_started_at = now
        throttle.blocked_until = None

    user = await db.scalar(select(UserAccount).where(UserAccount.username == username))
    valid = password_hasher.verify(payload.password, user.password_hash if user else dummy_password_hash)
    if not user or not valid or not user.is_active:
        if not throttle:
            throttle = AuthLoginThrottle(key=throttle_key, failures=0, window_started_at=now)
            db.add(throttle)
        throttle.failures += 1
        if throttle.failures >= 10:
            throttle.blocked_until = now + timedelta(minutes=15)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
        raise HTTPException(status_code=401, detail='Incorrect username or password.')

    if throttle:
        await db.delete(throttle)
    return await create_session(user, response, db)


@router.get('/me')
async def me(context: dict = Depends(session_context)) -> dict:
    return {'user': account_json(context['user']), 'csrf_token': context['session'].csrf_token}


@router.patch('/me')
async def update_me(payload: SelfAccountPatch, context: dict = Depends(session_context), db: AsyncSession = Depends(get_db)) -> dict:
    user: UserAccount = context['user']
    if payload.username and payload.username != user.username:
        user.username = payload.username
    if payload.password:
        user.password_hash = password_hasher.hash(payload.password)
    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail='That username is already in use.') from exc
    return account_json(user)


@router.post('/ws-ticket', status_code=status.HTTP_201_CREATED)
async def create_dashboard_ws_ticket(context: dict = Depends(session_context), db: AsyncSession = Depends(get_db)) -> dict:
    now = utcnow()
    session = context['session']
    await db.execute(delete(AuthWebSocketTicket).where(
        or_(AuthWebSocketTicket.session_token_hash == session.token_hash, AuthWebSocketTicket.expires_at <= now)
    ))
    raw_ticket = secrets.token_urlsafe(32)
    db.add(AuthWebSocketTicket(
        ticket_hash=digest(raw_ticket),
        session_token_hash=session.token_hash,
        expires_at=now + WS_TICKET_LIFETIME,
    ))
    await db.commit()
    return {'ticket': raw_ticket}


@router.post('/logout', status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, context: dict = Depends(session_context), db: AsyncSession = Depends(get_db)) -> Response:
    await db.delete(context['session'])
    await db.commit()
    response.delete_cookie(SESSION_COOKIE, path='/', secure=settings.cookie_secure, httponly=True, samesite=settings.cookie_samesite)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get('/users')
async def list_users(db: AsyncSession = Depends(get_db), _: UserAccount = Depends(require_admin)) -> list[dict]:
    users = (await db.scalars(select(UserAccount).order_by(UserAccount.created_at, UserAccount.id))).all()
    return [account_json(user) for user in users]


@router.post('/users', status_code=status.HTTP_201_CREATED)
async def create_employee(payload: EmployeeCreate, db: AsyncSession = Depends(get_db), _: UserAccount = Depends(require_admin)) -> dict:
    user = UserAccount(
        username=payload.username,
        full_name=payload.full_name.strip(),
        password_hash=password_hasher.hash(payload.password),
        role='employee',
        is_active=True,
        permissions_json=json.dumps(payload.permissions),
    )
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail='That username is already in use.') from exc
    return account_json(user)


@router.patch('/users/{user_id}')
async def update_employee(user_id: int, payload: EmployeePatch, db: AsyncSession = Depends(get_db), _: UserAccount = Depends(require_admin)) -> dict:
    user = await db.get(UserAccount, user_id)
    if not user or user.role != 'employee':
        raise HTTPException(status_code=404, detail='Employee account not found.')
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.username is not None:
        user.username = payload.username
    if payload.password:
        user.password_hash = password_hasher.hash(payload.password)
    if payload.permissions is not None:
        user.permissions_json = json.dumps(payload.permissions)
    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail='That username is already in use.') from exc
    return account_json(user)

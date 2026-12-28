"""OCPI 2.2.1 Roaming API (strictly separated from OCPP 1.6J).

Never claims roaming is operational until interoperability tests are explicitly verified.
"""
from __future__ import annotations

import hashlib
import secrets
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.database import get_db
from ..core.security import require_admin, require_permission
from ..models import Charger, Connector, OcpiCdr, OcpiPartner, OcpiSession, OcpiToken, Station, Tariff
from ..ocpp.protocol import utc_now_iso

ocpi_admin_router = APIRouter(prefix='/ocpi', tags=['OCPI roaming management'])
ocpi_protocol_router = APIRouter(prefix='/ocpi', tags=['OCPI 2.2.1 protocol'])


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _ocpi_envelope(data: Any, status_code: int = 1000, status_message: str = 'Success') -> dict[str, Any]:
    return {
        'data': data,
        'status_code': status_code,
        'status_message': status_message,
        'timestamp': utc_now_iso(),
    }


async def _require_ocpi_token(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> OcpiPartner:
    if not authorization or not authorization.lower().startswith('token '):
        raise HTTPException(401, 'OCPI Authorization: Token <token> header required.')
    raw = authorization.split(' ', 1)[1].strip()
    partner = await db.scalar(select(OcpiPartner).where(OcpiPartner.token_hash == _hash_token(raw)))
    if not partner or partner.status == 'SUSPENDED':
        raise HTTPException(401, 'Invalid or suspended OCPI credentials token.')
    return partner


class OcpiPartnerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    role: str = Field(default='EMSP', pattern='^(CPO|EMSP)$')
    country_code: str = Field(default='IN', min_length=2, max_length=2)
    party_id: str = Field(min_length=2, max_length=3)
    versions_url: str = ''


class OcpiInteroperabilityVerify(BaseModel):
    verified: bool
    note: str = Field(min_length=3, max_length=500)


class OcpiTokenCreate(BaseModel):
    country_code: str = Field(default='IN', min_length=2, max_length=2)
    party_id: str = Field(min_length=2, max_length=3)
    uid: str = Field(min_length=2, max_length=64)
    token_type: str = Field(default='RFID', pattern='^(RFID|APP_USER|AD_HOC_USER)$')
    contract_id: str = ''
    issuer: str = ''
    valid: bool = True
    whitelist: str = Field(default='ALLOWED', pattern='^(ALWAYS|ALLOWED|ALLOWED_OFFLINE|NEVER)$')


class OcpiSessionCreate(BaseModel):
    party_id: str = Field(min_length=2, max_length=3)
    country_code: str = Field(default='IN', min_length=2, max_length=2)
    location_id: str
    evse_uid: str
    connector_id: str = '1'
    token_uid: str
    local_transaction_id: str = ''
    kwh: float = 0.0
    total_cost_excl_vat: float = 0.0
    status: str = Field(default='ACTIVE', pattern='^(PENDING|ACTIVE|COMPLETED|INVALID)$')


class OcpiCdrCreate(BaseModel):
    party_id: str = Field(min_length=2, max_length=3)
    country_code: str = Field(default='IN', min_length=2, max_length=2)
    ocpi_session_id: str
    token_uid: str
    location_id: str
    evse_uid: str
    total_energy_kwh: float = Field(ge=0)
    total_time_hours: float = Field(ge=0)
    total_cost_excl_vat: float = Field(ge=0)
    gst_percent: float = Field(default=18.0, ge=0, le=100)


async def _project_locations(db: AsyncSession) -> list[dict[str, Any]]:
    stations = (await db.scalars(select(Station).order_by(Station.id))).all()
    out = []
    for s in stations:
        chargers = (await db.scalars(select(Charger).where(Charger.station_id == s.id))).all()
        evses = []
        for c in chargers:
            conns = (await db.scalars(select(Connector).where(Connector.charger_id == c.charger_id).order_by(Connector.connector_no))).all()
            evse_status = 'AVAILABLE' if c.status in {'Available', 'Online'} else ('CHARGING' if c.status == 'Charging' else ('OUTOFORDER' if c.status == 'Faulted' else 'UNKNOWN'))
            evses.append({
                'uid': c.charger_id,
                'evse_id': f'{settings.ocpi_country_code}*{settings.ocpi_party_id}*E{c.charger_id}',
                'status': evse_status,
                'connectors': [
                    {
                        'id': str(cn.connector_no),
                        'standard': 'IEC_62196_T2_COMBO' if 'ccs' in (cn.connector_type or '').lower() else 'IEC_62196_T2',
                        'format': 'CABLE' if (cn.current_type or 'DC').upper() == 'DC' else 'SOCKET',
                        'power_type': 'DC' if (cn.current_type or 'DC').upper() == 'DC' else 'AC_3_PHASE',
                        'max_electric_power': int(round(float(cn.max_power_kw or c.power_kw or 0) * 1000)),
                    }
                    for cn in conns
                ],
                'last_updated': c.updated_at or utc_now_iso(),
            })
        out.append({
            'country_code': settings.ocpi_country_code,
            'party_id': settings.ocpi_party_id,
            'id': f'LOC-{s.id}',
            'publish': s.status == 'Active',
            'name': s.name,
            'address': s.address or s.city,
            'city': s.city,
            'postal_code': s.postal_code,
            'country': 'IND',
            'coordinates': {'latitude': f'{s.latitude:.6f}', 'longitude': f'{s.longitude:.6f}'},
            'evses': evses,
            'time_zone': s.timezone or 'Asia/Kolkata',
            'last_updated': s.updated_at or utc_now_iso(),
        })
    return out


async def _project_tariffs(db: AsyncSession) -> list[dict[str, Any]]:
    tariffs = (await db.scalars(select(Tariff).order_by(Tariff.id))).all()
    now = utc_now_iso()
    out = []
    for t in tariffs:
        comps = [{'type': 'ENERGY', 'price': round(float(t.selling_price or 0), 2), 'vat': float(t.gst_percent or 18), 'step_size': 1}]
        if t.per_minute_rate:
            comps.append({'type': 'TIME', 'price': round(float(t.per_minute_rate) * 60, 2), 'vat': float(t.gst_percent or 18), 'step_size': 60})
        if t.session_fee:
            comps.append({'type': 'FLAT', 'price': round(float(t.session_fee), 2), 'vat': float(t.gst_percent or 18), 'step_size': 1})
        out.append({
            'country_code': settings.ocpi_country_code,
            'party_id': settings.ocpi_party_id,
            'id': f'TAR-{t.id}',
            'currency': 'INR',
            'elements': [{'price_components': comps}],
            'last_updated': now,
        })
    return out


# ── Admin OCPI Management Routes (/api/v1/ocpi/*) ───────────────────────────


@ocpi_admin_router.get('/status')
async def ocpi_status(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'analytics.read', 'settings.manage')),
):
    partners = (await db.scalars(select(OcpiPartner))).all()
    verified_partners = [p for p in partners if p.interoperability_verified and p.status == 'REGISTERED']
    return {
        'ocpi_version': '2.2.1',
        'country_code': settings.ocpi_country_code,
        'party_id': settings.ocpi_party_id,
        'operational': len(verified_partners) > 0,
        'interoperability_status': 'verified' if verified_partners else 'unverified',
        'notice': (
            f'{len(verified_partners)} roaming partner(s) verified via interoperability tests.'
            if verified_partners
            else 'Roaming is NOT operational yet. Complete OCPI interoperability tests with a partner before going live.'
        ),
        'partners_total': len(partners),
        'partners_verified': len(verified_partners),
    }


@ocpi_admin_router.get('/partners')
async def list_ocpi_partners(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'settings.manage')),
):
    rows = (await db.scalars(select(OcpiPartner).order_by(OcpiPartner.id.desc()))).all()
    return [
        {
            'id': p.id,
            'name': p.name,
            'role': p.role,
            'country_code': p.country_code,
            'party_id': p.party_id,
            'versions_url': p.versions_url,
            'ocpi_version': p.ocpi_version,
            'status': p.status,
            'interoperability_verified': bool(p.interoperability_verified),
            'interoperability_note': p.interoperability_note,
            'created_at': p.created_at,
        }
        for p in rows
    ]


@ocpi_admin_router.post('/partners', status_code=201)
async def create_ocpi_partner(
    payload: OcpiPartnerCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    raw_token = f'ocpi_{secrets.token_urlsafe(24)}'
    now = utc_now_iso()
    partner = OcpiPartner(
        name=payload.name.strip(),
        role=payload.role,
        country_code=payload.country_code.upper(),
        party_id=payload.party_id.upper(),
        versions_url=payload.versions_url.strip(),
        token_hash=_hash_token(raw_token),
        status='PENDING',
        interoperability_verified=False,
        interoperability_note='Interoperability tests not yet completed.',
        created_at=now,
        updated_at=now,
    )
    db.add(partner)
    await db.commit()
    await db.refresh(partner)
    return {
        'id': partner.id,
        'name': partner.name,
        'role': partner.role,
        'party_id': partner.party_id,
        'status': partner.status,
        'interoperability_verified': False,
        'credentials_token': raw_token,  # shown once at registration
    }


@ocpi_admin_router.post('/partners/{partner_id}/verify-interoperability')
async def verify_ocpi_interoperability(
    partner_id: int,
    payload: OcpiInteroperabilityVerify,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    partner = await db.get(OcpiPartner, partner_id)
    if not partner:
        raise HTTPException(404, 'OCPI partner not found')
    partner.interoperability_verified = payload.verified
    partner.interoperability_note = payload.note.strip()
    partner.status = 'REGISTERED' if payload.verified else 'PENDING'
    partner.updated_at = utc_now_iso()
    await db.commit()
    return {'id': partner.id, 'status': partner.status, 'interoperability_verified': partner.interoperability_verified}


@ocpi_admin_router.get('/locations')
async def admin_ocpi_locations(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'analytics.read')),
):
    return await _project_locations(db)


@ocpi_admin_router.get('/tariffs')
async def admin_ocpi_tariffs(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'tariffs.manage')),
):
    return await _project_tariffs(db)


@ocpi_admin_router.get('/tokens')
async def list_ocpi_tokens(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'sessions.read')),
):
    rows = (await db.scalars(select(OcpiToken).order_by(OcpiToken.id.desc()))).all()
    return [
        {'id': t.id, 'country_code': t.country_code, 'party_id': t.party_id, 'uid': t.uid, 'token_type': t.token_type, 'contract_id': t.contract_id, 'issuer': t.issuer, 'valid': t.valid, 'whitelist': t.whitelist, 'last_updated': t.last_updated}
        for t in rows
    ]


@ocpi_admin_router.post('/tokens', status_code=201)
async def create_ocpi_token(
    payload: OcpiTokenCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage')),
):
    if await db.scalar(select(OcpiToken).where(OcpiToken.uid == payload.uid.strip())):
        raise HTTPException(409, 'OCPI token UID already exists.')
    tok = OcpiToken(**payload.model_dump(), last_updated=utc_now_iso())
    db.add(tok)
    await db.commit()
    await db.refresh(tok)
    return {'id': tok.id, 'uid': tok.uid, 'valid': tok.valid}


@ocpi_admin_router.post('/tokens/{uid}/authorize')
async def authorize_ocpi_token(
    uid: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'ocpp.operate')),
):
    tok = await db.scalar(select(OcpiToken).where(OcpiToken.uid == uid))
    if not tok:
        return {'allowed': 'UNKNOWN', 'uid': uid}
    if not tok.valid or tok.whitelist == 'NEVER':
        return {'allowed': 'BLOCKED', 'uid': uid}
    return {'allowed': 'ALLOWED', 'uid': uid, 'party_id': tok.party_id, 'contract_id': tok.contract_id}


@ocpi_admin_router.get('/sessions')
async def list_ocpi_sessions(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'sessions.read')),
):
    rows = (await db.scalars(select(OcpiSession).order_by(OcpiSession.id.desc()))).all()
    return [
        {
            'id': s.id,
            'ocpi_session_id': s.ocpi_session_id,
            'party_id': s.party_id,
            'location_id': s.location_id,
            'evse_uid': s.evse_uid,
            'token_uid': s.token_uid,
            'kwh': s.kwh,
            'total_cost_excl_vat': s.total_cost_excl_vat,
            'status': s.status,
            'start_date_time': s.start_date_time,
            'end_date_time': s.end_date_time,
        }
        for s in rows
    ]


@ocpi_admin_router.post('/sessions', status_code=201)
async def create_ocpi_session(
    payload: OcpiSessionCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage')),
):
    now = utc_now_iso()
    s = OcpiSession(
        ocpi_session_id=f'OCPI-S-{secrets.token_hex(4).upper()}',
        country_code=payload.country_code.upper(),
        party_id=payload.party_id.upper(),
        local_transaction_id=payload.local_transaction_id,
        location_id=payload.location_id,
        evse_uid=payload.evse_uid,
        connector_id=payload.connector_id,
        token_uid=payload.token_uid,
        kwh=payload.kwh,
        total_cost_excl_vat=payload.total_cost_excl_vat,
        status=payload.status,
        start_date_time=now,
        last_updated=now,
    )
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return {'ocpi_session_id': s.ocpi_session_id, 'status': s.status}


@ocpi_admin_router.get('/cdrs')
async def list_ocpi_cdrs(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage', 'sessions.read')),
):
    rows = (await db.scalars(select(OcpiCdr).order_by(OcpiCdr.id.desc()))).all()
    return [
        {
            'id': c.id,
            'cdr_id': c.cdr_id,
            'party_id': c.party_id,
            'ocpi_session_id': c.ocpi_session_id,
            'token_uid': c.token_uid,
            'total_energy_kwh': c.total_energy_kwh,
            'total_time_hours': c.total_time_hours,
            'total_cost_excl_vat': c.total_cost_excl_vat,
            'total_cost_incl_vat': c.total_cost_incl_vat,
            'currency': c.currency,
            'last_updated': c.last_updated,
        }
        for c in rows
    ]


@ocpi_admin_router.post('/cdrs', status_code=201)
async def create_ocpi_cdr(
    payload: OcpiCdrCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('partners.manage')),
):
    now = utc_now_iso()
    incl = round(payload.total_cost_excl_vat * (1 + payload.gst_percent / 100.0), 2)
    cdr = OcpiCdr(
        cdr_id=f'CDR-{secrets.token_hex(4).upper()}',
        country_code=payload.country_code.upper(),
        party_id=payload.party_id.upper(),
        ocpi_session_id=payload.ocpi_session_id,
        token_uid=payload.token_uid,
        location_id=payload.location_id,
        evse_uid=payload.evse_uid,
        total_energy_kwh=payload.total_energy_kwh,
        total_time_hours=payload.total_time_hours,
        total_cost_excl_vat=round(payload.total_cost_excl_vat, 2),
        total_cost_incl_vat=incl,
        currency='INR',
        start_date_time=now,
        end_date_time=now,
        last_updated=now,
    )
    db.add(cdr)
    await db.commit()
    await db.refresh(cdr)
    return {'cdr_id': cdr.cdr_id, 'total_cost_incl_vat': cdr.total_cost_incl_vat}


# ── OCPI 2.2.1 Protocol Endpoints (/ocpi/*, Token-authenticated) ─────────────


@ocpi_protocol_router.get('/versions')
async def ocpi_versions(request: Request, _partner: OcpiPartner = Depends(_require_ocpi_token)):
    base = (settings.ocpi_base_url or str(request.base_url)).rstrip('/')
    return _ocpi_envelope([{'version': '2.2.1', 'url': f'{base}/ocpi/2.2.1'}])


@ocpi_protocol_router.get('/2.2.1')
async def ocpi_version_details(request: Request, _partner: OcpiPartner = Depends(_require_ocpi_token)):
    base = (settings.ocpi_base_url or str(request.base_url)).rstrip('/')
    return _ocpi_envelope({
        'version': '2.2.1',
        'endpoints': [
            {'identifier': 'locations', 'role': 'SENDER', 'url': f'{base}/ocpi/2.2.1/locations'},
            {'identifier': 'tariffs', 'role': 'SENDER', 'url': f'{base}/ocpi/2.2.1/tariffs'},
            {'identifier': 'tokens', 'role': 'RECEIVER', 'url': f'{base}/ocpi/2.2.1/tokens'},
            {'identifier': 'sessions', 'role': 'SENDER', 'url': f'{base}/ocpi/2.2.1/sessions'},
            {'identifier': 'cdrs', 'role': 'SENDER', 'url': f'{base}/ocpi/2.2.1/cdrs'},
        ],
    })


@ocpi_protocol_router.get('/2.2.1/locations')
async def ocpi_get_locations(db: AsyncSession = Depends(get_db), _partner: OcpiPartner = Depends(_require_ocpi_token)):
    return _ocpi_envelope(await _project_locations(db))


@ocpi_protocol_router.get('/2.2.1/tariffs')
async def ocpi_get_tariffs(db: AsyncSession = Depends(get_db), _partner: OcpiPartner = Depends(_require_ocpi_token)):
    return _ocpi_envelope(await _project_tariffs(db))


@ocpi_protocol_router.get('/2.2.1/tokens')
async def ocpi_get_tokens(db: AsyncSession = Depends(get_db), _partner: OcpiPartner = Depends(_require_ocpi_token)):
    rows = (await db.scalars(select(OcpiToken))).all()
    return _ocpi_envelope([{'uid': t.uid, 'type': t.token_type, 'party_id': t.party_id, 'valid': t.valid, 'whitelist': t.whitelist} for t in rows])


@ocpi_protocol_router.get('/2.2.1/sessions')
async def ocpi_get_sessions(db: AsyncSession = Depends(get_db), _partner: OcpiPartner = Depends(_require_ocpi_token)):
    rows = (await db.scalars(select(OcpiSession))).all()
    return _ocpi_envelope([{'id': s.ocpi_session_id, 'kwh': s.kwh, 'status': s.status, 'evse_uid': s.evse_uid} for s in rows])


@ocpi_protocol_router.get('/2.2.1/cdrs')
async def ocpi_get_cdrs(db: AsyncSession = Depends(get_db), _partner: OcpiPartner = Depends(_require_ocpi_token)):
    rows = (await db.scalars(select(OcpiCdr))).all()
    return _ocpi_envelope([{'id': c.cdr_id, 'total_energy': c.total_energy_kwh, 'total_cost': {'excl_vat': c.total_cost_excl_vat, 'incl_vat': c.total_cost_incl_vat}} for c in rows])

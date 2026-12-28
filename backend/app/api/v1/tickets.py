from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import MaintenanceTicket

router = APIRouter(prefix='/tickets', tags=['tickets'], dependencies=[Depends(require_permission('tickets.manage'))])

VALID_STATUSES = [
    'Open',
    'Assigned',
    'In progress',
    'On hold',
    'Waiting for parts',
    'Resolved',
    'Closed',
    'Cancelled',
]


def _serialize_ticket(t: MaintenanceTicket) -> dict:
    is_sr = bool((t.complaint_id or '').strip() or (t.customer_name or '').strip() or (t.issue_category or '').strip())
    return {
        'id': t.id,
        'title': t.title,
        'charger': t.charger_id or '—',
        'priority': t.priority or 'Medium',
        'status': t.status or 'Open',
        'assignee': t.assignee or '—',
        'site_visit': t.site_visit or 'No',
        'description': t.description or '',
        'updated_at': t.updated_at or '',
        'complaint_id': t.complaint_id or '',
        'customer_name': t.customer_name or '',
        'customer_phone': t.customer_phone or '',
        'customer_email': t.customer_email or '',
        'issue_category': t.issue_category or '',
        'complaint_date': t.complaint_date or '',
        'remarks': t.remarks or '',
        'is_service_request': is_sr,
    }


@router.get('')
async def list_tickets(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(MaintenanceTicket).order_by(MaintenanceTicket.id.desc()))).all()
    return [_serialize_ticket(t) for t in rows]


@router.get('/counts')
async def ticket_counts(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(MaintenanceTicket))).all()
    return {
        'All': len(rows),
        **{s: sum(1 for t in rows if (t.status or '').lower() == s.lower()) for s in VALID_STATUSES},
    }


@router.post('', status_code=201)
async def create_ticket(payload: dict, db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    t = MaintenanceTicket(
        title=str(payload.get('title') or 'New ticket').strip(),
        charger_id=str(payload.get('charger') or payload.get('charger_id') or '—').strip() or '—',
        priority=str(payload.get('priority') or 'Medium').strip(),
        status=str(payload.get('status') or 'Open').strip(),
        assignee=str(payload.get('assignee') or '—').strip() or '—',
        site_visit=str(payload.get('site_visit') or 'No').strip(),
        description=str(payload.get('description') or '').strip(),
        customer_name=str(payload.get('customer_name') or '').strip(),
        customer_phone=str(payload.get('customer_phone') or '').strip(),
        customer_email=str(payload.get('customer_email') or '').strip(),
        issue_category=str(payload.get('issue_category') or '').strip(),
        complaint_date=str(payload.get('complaint_date') or now.strftime('%Y-%m-%d')).strip(),
        remarks=str(payload.get('remarks') or '').strip(),
        updated_at=now.strftime('%m/%d/%Y'),
    )
    db.add(t)
    await db.commit()
    await db.refresh(t)
    return _serialize_ticket(t)


@router.patch('/{ticket_id}')
async def update_ticket(ticket_id: int, payload: dict, db: AsyncSession = Depends(get_db)):
    t = await db.get(MaintenanceTicket, ticket_id)
    if not t:
        raise HTTPException(404, 'Ticket not found')
    if 'title' in payload and payload['title'] is not None:
        t.title = str(payload['title']).strip() or t.title
    if 'charger' in payload or 'charger_id' in payload:
        t.charger_id = str(payload.get('charger') or payload.get('charger_id') or '—').strip() or '—'
    if 'priority' in payload and payload['priority']:
        t.priority = str(payload['priority']).strip()
    if 'status' in payload and payload['status']:
        t.status = str(payload['status']).strip()
    if 'assignee' in payload and payload['assignee'] is not None:
        t.assignee = str(payload['assignee']).strip() or '—'
    if 'site_visit' in payload and payload['site_visit']:
        t.site_visit = str(payload['site_visit']).strip()
    if 'description' in payload and payload['description'] is not None:
        t.description = str(payload['description']).strip()
    if 'issue_category' in payload and payload['issue_category'] is not None:
        t.issue_category = str(payload['issue_category']).strip()
    if 'remarks' in payload and payload['remarks'] is not None:
        t.remarks = str(payload['remarks']).strip()
    t.updated_at = datetime.now(timezone.utc).strftime('%m/%d/%Y')
    await db.commit()
    await db.refresh(t)
    return _serialize_ticket(t)


@router.delete('/{ticket_id}', status_code=204)
async def delete_ticket(ticket_id: int, db: AsyncSession = Depends(get_db)):
    t = await db.get(MaintenanceTicket, ticket_id)
    if not t:
        raise HTTPException(404, 'Ticket not found')
    await db.delete(t)
    await db.commit()

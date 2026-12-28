from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import get_db
from ...core.security import require_permission
from ...models import Charger, ChargingSession, Station
from ...schemas import ChatMessage

router = APIRouter(prefix='/ai', tags=['ai assistant'], dependencies=[Depends(require_permission('analytics.read'))])


@router.post('/chat')
async def chat(payload: ChatMessage, db: AsyncSession = Depends(get_db)):
    q = payload.message.lower()
    sessions = await db.scalar(select(func.count()).select_from(ChargingSession)) or 0
    revenue = float(await db.scalar(select(func.sum(ChargingSession.amount_inr))) or 0)
    energy = float(await db.scalar(select(func.sum(ChargingSession.energy_kwh))) or 0)
    chargers = (await db.scalars(select(Charger))).all()
    stations = (await db.scalars(select(Station))).all()
    offline_count = sum(1 for c in chargers if not c.is_online)

    if any(k in q for k in ('revenue', 'earning', 'income')):
        answer = f'Your network has recorded ₹{revenue:,.2f} across {sessions} charging session(s).'
    elif 'station' in q:
        names = ', '.join(s.name for s in stations[:5]) if stations else 'none registered yet'
        answer = f'There are {len(stations)} station(s) in the network ({names}).'
    elif 'offline' in q or 'charger' in q:
        answer = f'There are {offline_count} offline charger(s) out of {len(chargers)} registered charger(s).'
    elif 'energy' in q or 'kwh' in q:
        answer = f'The network has delivered {energy:,.3f} kWh across {sessions} charging session(s).'
    else:
        answer = f'Live database summary: {len(stations)} station(s), {len(chargers)} charger(s) ({offline_count} offline), {sessions} session(s), {energy:,.2f} kWh, ₹{revenue:,.2f} revenue.'
    return {'answer': answer, 'source': 'live_database_metrics'}

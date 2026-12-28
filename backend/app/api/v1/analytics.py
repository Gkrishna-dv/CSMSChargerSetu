from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import settings
from ...core.database import get_db
from ...core.security import require_permission
from ...models import (
    Charger,
    ChargingSession,
    Connector,
    CustomerProfile,
    InvoiceRecord,
    MaintenanceTicket,
    OcppCommandRecord,
    Partner,
    PartnerSettlement,
    PaymentOrder,
    Station,
    StatusIncident,
    Tariff,
    TelemetrySample,
)
from ...ocpp.manager import manager

router = APIRouter(prefix='/analytics', tags=['analytics'])


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        if raw.endswith('Z'):
            raw = raw[:-1] + '+00:00'
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        try:
            dt = datetime.strptime(raw[:10], '%Y-%m-%d')
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def _resolve_period_bounds(
    period: str,
    start_date: str | None,
    end_date: str | None,
) -> tuple[datetime, datetime, datetime, datetime]:
    now = datetime.now(timezone.utc)
    today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
    p = (period or '30d').lower()
    if p == 'custom' and start_date and end_date:
        s = _parse_iso_dt(start_date) or (today_end - timedelta(days=29))
        e = _parse_iso_dt(end_date) or today_end
        start_dt = s.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = e.replace(hour=23, minute=59, second=59, microsecond=999999)
        if end_dt < start_dt:
            start_dt, end_dt = end_dt, start_dt
    elif p == '7d':
        end_dt = today_end
        start_dt = (today_end - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif p == '90d':
        end_dt = today_end
        start_dt = (today_end - timedelta(days=89)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif p == 'this_month':
        end_dt = today_end
        start_dt = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif p == 'last_month':
        first_this = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end_dt = first_this - timedelta(microseconds=1)
        start_dt = end_dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif p == '6m':
        end_dt = today_end
        start_dt = (today_end - timedelta(days=179)).replace(hour=0, minute=0, second=0, microsecond=0)
    else:  # 30d default
        end_dt = today_end
        start_dt = (today_end - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)

    span = end_dt - start_dt
    prev_end = start_dt - timedelta(microseconds=1)
    prev_start = prev_end - span
    return start_dt, end_dt, prev_start, prev_end


def _pct_delta(curr: float, prev: float) -> float | None:
    if prev == 0:
        if curr == 0:
            return 0.0
        return None
    return round(((curr - prev) / prev) * 100.0, 1)


def _format_day_label(dt: datetime, granularity: str) -> tuple[str, str]:
    g = (granularity or 'day').lower()
    if g == 'month':
        return dt.strftime('%Y-%m'), dt.strftime('%b %Y')
    if g == 'week':
        week_start = dt - timedelta(days=dt.weekday())
        return week_start.strftime('%Y-%m-%d'), f'{week_start.day} {week_start.strftime("%b")}'
    return dt.strftime('%Y-%m-%d'), f'{dt.day} {dt.strftime("%b")}'


def _classify_end_reason(reason: str | None) -> str:
    raw = (reason or '').strip().lower()
    if not raw:
        return 'Other'
    if 'emergency' in raw:
        return 'Emergency stop'
    if 'evdisconnected' in raw or 'disconnect' in raw or 'unplug' in raw:
        return 'EV disconnected'
    if any(k in raw for k in ('remote', 'local', 'user', 'app', 'manual', 'customer')):
        return 'Stopped by EV user'
    if any(k in raw for k in ('complete', 'full', 'target', 'soc', 'deauthorized', 'finished')):
        return 'Charging completed'
    return 'Other'


@router.get('/report')
async def analytics_report(
    station_id: int | None = Query(default=None),
    charger_id: str | None = Query(default=None),
    period: str = Query(default='30d'),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    granularity: str = Query(default='day'),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'stations.manage', 'sessions.read')),
):
    start_dt, end_dt, prev_start_dt, prev_end_dt = _resolve_period_bounds(period, start_date, end_date)
    gran = (granularity or 'day').lower()
    if gran not in {'day', 'week', 'month'}:
        gran = 'day'

    stations_all = (await db.scalars(select(Station))).all()
    chargers_all = (await db.scalars(select(Charger))).all()
    connectors_all = (await db.scalars(select(Connector))).all()
    tariffs_all = (await db.scalars(select(Tariff))).all()
    sessions_all = (await db.scalars(select(ChargingSession))).all()
    orders_all = (await db.scalars(select(PaymentOrder))).all()
    invoices_all = (await db.scalars(select(InvoiceRecord))).all()
    commands_all = (await db.scalars(select(OcppCommandRecord))).all()
    telemetry_all = (await db.scalars(select(TelemetrySample))).all()

    station_map = {s.id: s for s in stations_all}
    tariff_map = {t.id: t for t in tariffs_all}
    order_by_session = {o.session_id: o for o in orders_all if o.session_id}
    invoice_by_session = {i.session_id: i for i in invoices_all if i.session_id}

    filtered_stations = [s for s in stations_all if station_id is None or s.id == station_id]
    allowed_station_ids = {s.id for s in filtered_stations}

    filtered_chargers = [
        c for c in chargers_all
        if c.station_id in allowed_station_ids and (not charger_id or c.charger_id == charger_id)
    ]
    allowed_charger_ids = {c.charger_id for c in filtered_chargers}
    allowed_charger_pk = {c.id for c in filtered_chargers}
    filtered_connectors = [cn for cn in connectors_all if cn.charger_id in allowed_charger_pk]

    def _session_matches_scope(s: ChargingSession) -> bool:
        if station_id is not None and s.station_id != station_id:
            return False
        if charger_id and s.charger_id != charger_id:
            return False
        return True

    def _session_source(s: ChargingSession) -> str:
        if s.roaming and (s.roaming_partner or '').strip():
            return s.roaming_partner.strip()
        if (s.session_type or '').upper() == 'RFID' or s.rfid_user_id is not None:
            return 'RFID'
        order = order_by_session.get(s.transaction_id)
        if order and order.payment_method:
            pm = order.payment_method.strip()
            if pm.lower() == 'wallet':
                return 'Wallet'
            return pm
        net = (s.payment_network or '').strip()
        if net and net.lower() != 'direct':
            return net
        if (s.session_type or '').upper() in {'UPI', 'WALLET'}:
            return 'Wallet'
        return 'Direct'

    def _session_financials(s: ChargingSession) -> tuple[float, float, float, float]:
        """Returns (gross, fees_and_tax, net, electricity_rate)."""
        tariff = tariff_map.get(s.tariff_id) if s.tariff_id else None
        gst_pct = float(tariff.gst_percent) if tariff and tariff.gst_percent is not None else float(settings.gst_percent or 18.0)
        elec_rate = float(tariff.electricity_rate) if tariff and tariff.electricity_rate is not None else 10.0

        inv = invoice_by_session.get(s.transaction_id)
        if inv:
            gross = float(inv.total_inr or 0.0)
            tax = float(inv.tax_inr or 0.0)
            net = float(inv.subtotal_inr or max(0.0, gross - tax))
            return gross, tax, net, elec_rate

        gross = float(s.amount_inr or 0.0)
        if gross > 0 and gst_pct > 0:
            net = gross / (1.0 + gst_pct / 100.0)
            tax = gross - net
        else:
            net = gross
            tax = 0.0
        return gross, tax, net, elec_rate

    curr_sessions: list[tuple[ChargingSession, datetime]] = []
    prev_sessions: list[tuple[ChargingSession, datetime]] = []

    for s in sessions_all:
        if not _session_matches_scope(s):
            continue
        dt = _parse_iso_dt(s.started_at)
        if not dt:
            continue
        if start_dt <= dt <= end_dt:
            curr_sessions.append((s, dt))
        elif prev_start_dt <= dt <= prev_end_dt:
            prev_sessions.append((s, dt))

    # Build continuous date buckets for chart
    buckets: list[tuple[str, str]] = []
    seen_buckets: set[str] = set()
    cursor = start_dt
    step = timedelta(days=1)
    while cursor <= end_dt:
        k, lbl = _format_day_label(cursor, gran)
        if k not in seen_buckets:
            seen_buckets.add(k)
            buckets.append((k, lbl))
        cursor += step

    series_rev: dict[str, dict[str, float]] = {k: defaultdict(float) for k, _ in buckets}
    series_eng: dict[str, dict[str, float]] = {k: defaultdict(float) for k, _ in buckets}
    series_ses: dict[str, dict[str, int]] = {k: defaultdict(int) for k, _ in buckets}

    by_source_acc: dict[str, dict[str, float]] = {}
    station_acc: dict[int, dict[str, float]] = {
        s.id: {
            'sessions': 0,
            'energy': 0.0,
            'gross': 0.0,
            'net': 0.0,
            'duration_sec': 0.0,
            'not_started': 0,
            'free_energy': 0.0,
        }
        for s in filtered_stations
    }

    total_energy = 0.0
    total_gross = 0.0
    total_net = 0.0
    total_duration_sec = 0.0
    completed_count = 0
    roaming_completed = 0
    end_reasons = Counter()
    meter_delivered_kwh = 0.0
    free_energy_kwh = 0.0
    free_energy_inr = 0.0
    electricity_cost_total = 0.0

    for s, dt in curr_sessions:
        src = _session_source(s)
        gross, tax, net, elec_rate = _session_financials(s)
        energy = float(s.energy_kwh or 0.0)
        dur = float(s.duration_seconds or 0)
        bkey, _ = _format_day_label(dt, gran)

        total_energy += energy
        total_gross += gross
        total_net += net
        total_duration_sec += dur
        electricity_cost_total += energy * elec_rate

        if s.meter_stop_wh is not None and s.meter_stop_wh >= s.meter_start_wh:
            meter_kwh = (float(s.meter_stop_wh) - float(s.meter_start_wh)) / 1000.0
        elif s.latest_meter_wh and s.latest_meter_wh >= s.meter_start_wh:
            meter_kwh = (float(s.latest_meter_wh) - float(s.meter_start_wh)) / 1000.0
        else:
            meter_kwh = energy
        meter_delivered_kwh += max(meter_kwh, energy)

        # Free energy: energy delivered when gross == 0 or exceeding prepaid order value
        order = order_by_session.get(s.transaction_id)
        sess_free_kwh = 0.0
        sess_free_inr = 0.0
        if energy > 0 and gross <= 0:
            sess_free_kwh = energy
            rate = float(s.tariff_rate_inr_per_kwh or 0.0) or elec_rate
            sess_free_inr = energy * rate
        elif order and order.amount_inr and gross > float(order.amount_inr) and energy > 0:
            over_inr = gross - float(order.amount_inr)
            rate = gross / energy
            sess_free_kwh = over_inr / rate if rate > 0 else 0.0
            sess_free_inr = over_inr
        free_energy_kwh += sess_free_kwh
        free_energy_inr += sess_free_inr

        if s.status in {'Completed', 'Stopped'} or (s.ended_at and s.status != 'Failed'):
            completed_count += 1
            if s.roaming:
                roaming_completed += 1
            end_reasons[_classify_end_reason(s.stop_reason or s.end_reason)] += 1

        if bkey in series_rev:
            series_rev[bkey][src] += gross
            series_eng[bkey][src] += energy
            series_ses[bkey][src] += 1

        if src not in by_source_acc:
            by_source_acc[src] = {'sessions': 0, 'energy': 0.0, 'gross': 0.0, 'fees_tax': 0.0, 'net': 0.0}
        by_source_acc[src]['sessions'] += 1
        by_source_acc[src]['energy'] += energy
        by_source_acc[src]['gross'] += gross
        by_source_acc[src]['fees_tax'] += tax
        by_source_acc[src]['net'] += net

        if s.station_id in station_acc:
            st_row = station_acc[s.station_id]
            st_row['sessions'] += 1
            st_row['energy'] += energy
            st_row['gross'] += gross
            st_row['net'] += net
            st_row['duration_sec'] += dur
            st_row['free_energy'] += sess_free_kwh

    # Previous period metrics for delta comparisons
    prev_energy = 0.0
    prev_gross = 0.0
    prev_net = 0.0
    prev_dur_sec = 0.0
    for s, _ in prev_sessions:
        gross, _, net, _ = _session_financials(s)
        prev_energy += float(s.energy_kwh or 0.0)
        prev_gross += gross
        prev_net += net
        prev_dur_sec += float(s.duration_seconds or 0)

    # Not-started counts from OcppCommandRecord (RemoteStartTransaction failures/timeouts)
    no_response = 0
    rejected_start = 0
    charger_to_station = {c.charger_id: c.station_id for c in chargers_all}
    for cmd in commands_all:
        if cmd.action != 'RemoteStartTransaction':
            continue
        if allowed_charger_ids and cmd.charger_id not in allowed_charger_ids:
            continue
        cdt = _parse_iso_dt(cmd.created_at)
        if not cdt or not (start_dt <= cdt <= end_dt):
            continue
        st = (cmd.status or '').lower()
        if st == 'timeout':
            no_response += 1
            sid = charger_to_station.get(cmd.charger_id)
            if sid in station_acc:
                station_acc[sid]['not_started'] += 1
        elif st in {'rejected', 'error', 'failed'}:
            rejected_start += 1
            sid = charger_to_station.get(cmd.charger_id)
            if sid in station_acc:
                station_acc[sid]['not_started'] += 1
    not_started_total = no_response + rejected_start

    # Outside any session telemetry energy (unlinked samples)
    outside_session_wh = 0.0
    for sample in telemetry_all:
        if (sample.transaction_id or '').strip():
            continue
        if allowed_charger_ids and sample.charger_id not in allowed_charger_ids:
            continue
        sdt = _parse_iso_dt(sample.timestamp)
        if sdt and start_dt <= sdt <= end_dt and sample.energy_wh:
            outside_session_wh += float(sample.energy_wh or 0.0)
    outside_session_kwh = round(outside_session_wh / 1000.0, 2)

    # Utilisation & Uptime
    period_seconds = max(1.0, (end_dt - start_dt).total_seconds())
    conn_count = max(1, len(filtered_connectors)) if filtered_chargers else 0
    utilisation = round(min(100.0, (total_duration_sec / (period_seconds * conn_count)) * 100.0), 1) if conn_count > 0 else 0.0
    prev_utilisation = round(min(100.0, (prev_dur_sec / (period_seconds * conn_count)) * 100.0), 1) if conn_count > 0 else 0.0

    online_chargers = sum(1 for c in filtered_chargers if c.charger_id in manager.chargers or c.is_online)
    uptime = round((online_chargers / len(filtered_chargers)) * 100.0, 1) if filtered_chargers else 0.0

    # Ordered sources by gross desc
    ordered_sources = [
        k for k, _ in sorted(by_source_acc.items(), key=lambda kv: (kv[1]['gross'], kv[1]['energy']), reverse=True)
    ]

    series_rows = [
        {
            'key': k,
            'label': lbl,
            'revenue': {src: round(series_rev[k].get(src, 0.0), 2) for src in ordered_sources},
            'energy': {src: round(series_eng[k].get(src, 0.0), 2) for src in ordered_sources},
            'sessions': {src: int(series_ses[k].get(src, 0)) for src in ordered_sources},
        }
        for k, lbl in buckets
    ]

    by_source_rows = [
        {
            'source': src,
            'sessions': int(v['sessions']),
            'energy_kwh': round(v['energy'], 2),
            'gross_inr': round(v['gross'], 2),
            'fees_and_tax_inr': round(v['fees_tax'], 2),
            'net_inr': round(v['net'], 2),
            'share_of_energy_pct': round((v['energy'] / total_energy) * 100.0, 1) if total_energy > 0 else 0.0,
        }
        for src, v in sorted(by_source_acc.items(), key=lambda kv: (kv[1]['gross'], kv[1]['energy']), reverse=True)
    ]

    station_rows = []
    for st in filtered_stations:
        st_chargers = [c for c in chargers_all if c.station_id == st.id]
        st_charger_pks = {c.id for c in st_chargers}
        st_conns = [cn for cn in connectors_all if cn.charger_id in st_charger_pks]
        st_online = sum(1 for c in st_chargers if c.charger_id in manager.chargers or c.is_online)
        st_uptime = round((st_online / len(st_chargers)) * 100.0, 1) if st_chargers else 0.0
        acc = station_acc[st.id]
        st_util = (
            round(min(100.0, (acc['duration_sec'] / (period_seconds * max(1, len(st_conns)))) * 100.0), 1)
            if st_chargers
            else 0.0
        )
        station_rows.append({
            'station_id': st.id,
            'station_name': st.name,
            'sessions': int(acc['sessions']),
            'energy_kwh': round(acc['energy'], 2),
            'gross_inr': round(acc['gross'], 2),
            'net_inr': round(acc['net'], 2),
            'utilisation_pct': st_util,
            'uptime_pct': st_uptime,
            'not_started': int(acc['not_started']),
            'free_energy_kwh': round(acc['free_energy'], 2),
        })
    station_rows.sort(key=lambda r: (r['gross_inr'], r['energy_kwh']), reverse=True)

    delivered_total = round(meter_delivered_kwh + outside_session_kwh, 2)
    paid_for_kwh = round(max(0.0, total_energy - free_energy_kwh), 2)
    avg_elec_rate = round(electricity_cost_total / total_energy, 2) if total_energy > 0 else 10.0
    net_after_elec = round(total_net - electricity_cost_total, 2)
    net_after_elec_per_kwh = round(net_after_elec / total_energy, 2) if total_energy > 0 else 0.0

    return {
        'period': {
            'code': period,
            'granularity': gran,
            'start_date': start_dt.strftime('%Y-%m-%d'),
            'end_date': end_dt.strftime('%Y-%m-%d'),
        },
        'kpis': {
            'energy_kwh': round(total_energy, 2),
            'energy_delta_pct': _pct_delta(total_energy, prev_energy),
            'revenue_inr': round(total_gross, 2),
            'revenue_delta_pct': _pct_delta(total_gross, prev_gross),
            'net_revenue_inr': round(total_net, 2),
            'net_revenue_delta_pct': _pct_delta(total_net, prev_net),
            'sessions': len(curr_sessions),
            'sessions_delta_pct': _pct_delta(float(len(curr_sessions)), float(len(prev_sessions))),
            'utilisation_pct': utilisation,
            'utilisation_delta_pct': _pct_delta(utilisation, prev_utilisation),
            'uptime_pct': uptime,
        },
        'sources': ordered_sources,
        'series': series_rows,
        'by_source': by_source_rows,
        'stations': station_rows,
        'session_outcomes': {
            'completed': completed_count,
            'of_which_roaming': roaming_completed,
            'not_started': not_started_total,
            'charger_no_response': no_response,
            'charger_rejected': rejected_start,
            'how_ended': [
                {'label': 'Stopped by EV user', 'count': int(end_reasons.get('Stopped by EV user', 0))},
                {'label': 'Charging completed', 'count': int(end_reasons.get('Charging completed', 0))},
                {'label': 'EV disconnected', 'count': int(end_reasons.get('EV disconnected', 0))},
                {'label': 'Other', 'count': int(end_reasons.get('Other', 0))},
                {'label': 'Emergency stop', 'count': int(end_reasons.get('Emergency stop', 0))},
            ],
        },
        'energy_matching': {
            'delivered_meter_kwh': delivered_total,
            'outside_any_session_kwh': outside_session_kwh,
            'in_recorded_sessions_kwh': round(total_energy, 2),
            'free_energy_kwh': round(free_energy_kwh, 2),
            'free_energy_inr': round(free_energy_inr, 2),
            'paid_for_kwh': paid_for_kwh,
            'electricity_cost_inr': round(electricity_cost_total, 2),
            'electricity_rate_per_kwh': avg_elec_rate,
            'net_revenue_after_electricity_inr': net_after_elec,
            'net_after_electricity_per_kwh': net_after_elec_per_kwh,
        },
    }


@router.get('/summary')
async def summary(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'chargers.manage', 'stations.manage', 'ocpp.operate', 'sessions.read')),
):
    stations_count = await db.scalar(select(func.count()).select_from(Station)) or 0
    chargers = (await db.scalars(select(Charger))).all()
    connectors = (await db.scalars(select(Connector))).all()
    partners_count = await db.scalar(select(func.count()).select_from(Partner)) or 0
    sessions = (await db.scalars(select(ChargingSession))).all()
    tickets_count = await db.scalar(select(func.count()).select_from(MaintenanceTicket)) or 0
    open_tickets = await db.scalar(
        select(func.count()).select_from(MaintenanceTicket).where(MaintenanceTicket.status == 'Open')
    ) or 0
    open_faults = await db.scalar(
        select(func.count())
        .select_from(StatusIncident)
        .where(StatusIncident.status == 'Faulted', StatusIncident.resolved.is_(False))
    ) or 0

    online_count = sum(1 for c in chargers if c.charger_id in manager.chargers or c.is_online)
    total_chargers = len(chargers)
    uptime = round((online_count / total_chargers) * 100, 1) if total_chargers > 0 else 0.0
    charging_connectors = sum(1 for x in connectors if x.status == 'Charging')
    utilization = round((charging_connectors / len(connectors)) * 100, 1) if connectors else 0.0

    completed = [s for s in sessions if s.duration_seconds and s.duration_seconds > 0]
    avg_duration_min = round((sum(s.duration_seconds for s in completed) / len(completed)) / 60, 1) if completed else 0.0

    revenue = sum(float(s.amount_inr or 0) for s in sessions)
    direct_revenue = sum(float(s.amount_inr or 0) for s in sessions if not s.roaming)
    roaming_revenue = sum(float(s.amount_inr or 0) for s in sessions if s.roaming)
    roaming_sessions = sum(1 for s in sessions if s.roaming)
    energy = sum(float(s.energy_kwh or 0) for s in sessions)
    live = sum(1 for s in sessions if s.status in {'Charging', 'Stopping'})
    interrupted = sum(1 for s in sessions if s.interrupted)
    connector_breakdown = dict(Counter(c.status or 'Unknown' for c in connectors))

    return {
        'liveCharging': live,
        'interruptedSessions': interrupted,
        'uptime': uptime,
        'utilization': utilization,
        'avgDuration': avg_duration_min,
        'energy': round(energy, 3),
        'revenue': round(revenue, 2),
        'directRevenue': round(direct_revenue, 2),
        'roamingRevenue': round(roaming_revenue, 2),
        'roamingSessions': roaming_sessions,
        'sessions': len(sessions),
        'stations': stations_count,
        'chargers': total_chargers,
        'onlineChargers': online_count,
        'offlineChargers': max(0, total_chargers - online_count),
        'connectors': len(connectors),
        'connectorBreakdown': connector_breakdown,
        'openFaults': open_faults,
        'partners': partners_count,
        'ticketsTotal': tickets_count,
        'ticketsOpen': open_tickets,
    }


@router.get('/top-stations')
async def top_stations(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'stations.manage', 'chargers.manage')),
):
    rows = (
        await db.execute(
            select(
                Station.id,
                Station.name,
                func.sum(ChargingSession.amount_inr).label('revenue'),
                func.sum(ChargingSession.energy_kwh).label('energy'),
                func.count(ChargingSession.id).label('sessions'),
            )
            .join(ChargingSession, ChargingSession.station_id == Station.id)
            .group_by(Station.id, Station.name)
            .order_by(func.sum(ChargingSession.energy_kwh).desc())
        )
    ).all()
    return [
        {
            'id': r.id,
            'name': r.name,
            'revenue': round(float(r.revenue or 0), 2),
            'energy': round(float(r.energy or 0), 3),
            'sessions': int(r.sessions or 0),
        }
        for r in rows
    ]


@router.get('/revenue-breakdown')
async def revenue_breakdown(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission('analytics.read', 'tariffs.manage', 'partners.manage')),
):
    invoices = (await db.scalars(select(InvoiceRecord))).all()
    orders = (await db.scalars(select(PaymentOrder))).all()
    customers = await db.scalar(select(func.count()).select_from(CustomerProfile)) or 0
    settlements = (await db.scalars(select(PartnerSettlement))).all()

    paid_orders = [o for o in orders if o.payment_status in {'Paid', 'PartiallyRefunded', 'Refunded'}]
    method_totals: dict[str, float] = {}
    for o in paid_orders:
        net = max(0.0, float(o.amount_inr or 0) - float(o.refunded_amount_inr or 0))
        method_totals[o.payment_method] = round(method_totals.get(o.payment_method, 0.0) + net, 2)

    return {
        'invoiced_subtotal_inr': round(sum(float(i.subtotal_inr or 0) for i in invoices), 2),
        'invoiced_tax_inr': round(sum(float(i.tax_inr or 0) for i in invoices), 2),
        'invoiced_total_inr': round(sum(float(i.total_inr or 0) for i in invoices), 2),
        'invoices_count': len(invoices),
        'payment_methods': method_totals,
        'customers_count': customers,
        'settlements_total_inr': round(sum(float(s.partner_share_inr or 0) for s in settlements), 2),
        'settlements_paid_inr': round(sum(float(s.partner_share_inr or 0) for s in settlements if s.status == 'Paid'), 2),
        'settlements_pending_inr': round(sum(float(s.partner_share_inr or 0) for s in settlements if s.status != 'Paid'), 2),
    }

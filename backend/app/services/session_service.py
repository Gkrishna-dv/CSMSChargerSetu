"""Charging session lifecycle, telemetry persistence, and recovery service."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from secrets import token_hex

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.charger import Charger, Connector, TelemetrySample
from ..models.session import ChargingSession, RfidUser, Tariff
from ..ocpp.protocol import ParsedMeterReading, parse_iso_utc, utc_now_iso
from .rfid_service import authorize_id_tag


def _round_decimal(value: float | Decimal, places: str = '0.001') -> float:
    return float(Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def compute_duration_seconds(started_at: str | None, ended_at: str | None) -> int:
    start_dt = parse_iso_utc(started_at)
    end_dt = parse_iso_utc(ended_at) or parse_iso_utc(utc_now_iso())
    if not start_dt or not end_dt:
        return 0
    return max(0, int((end_dt - start_dt).total_seconds()))


async def next_ocpp_transaction_id(db: AsyncSession) -> int:
    current_max = await db.scalar(select(func.max(ChargingSession.ocpp_transaction_id)))
    return int(current_max or 0) + 1


async def ensure_connector(
    db: AsyncSession,
    charger: Charger,
    connector_no: int,
    default_status: str = 'Available',
) -> Connector:
    connector = await db.scalar(
        select(Connector).where(
            Connector.charger_id == charger.charger_id,
            Connector.connector_no == connector_no,
        )
    )
    if connector is None:
        connector = Connector(
            charger_id=charger.charger_id,
            connector_no=connector_no,
            status=default_status,
            current_type=charger.power_type or 'DC',
            connector_type='CCS2' if (charger.power_type or 'DC').upper() == 'DC' else 'Type 2',
            max_power_kw=charger.power_kw,
            last_status_at=utc_now_iso(),
        )
        db.add(connector)
        await db.flush()
        if connector_no > (charger.connector_count or 0):
            charger.connector_count = connector_no
    return connector


async def get_charger_tariff(db: AsyncSession, charger: Charger) -> Tariff | None:
    if charger.tariff_id:
        tariff = await db.get(Tariff, charger.tariff_id)
        if tariff is not None:
            return tariff
    return None


async def start_session_from_ocpp(
    db: AsyncSession,
    charger: Charger,
    connector_no: int,
    id_tag: str,
    meter_start_wh: float,
    started_at: str | None = None,
) -> tuple[ChargingSession | None, dict]:
    """Process OCPP StartTransaction. Returns (session_or_none, idTagInfo)."""
    id_tag_info, rfid_user = await authorize_id_tag(db, id_tag, charger_id=charger.charger_id)
    if id_tag_info['status'] != 'Accepted':
        return None, id_tag_info

    ts = started_at or utc_now_iso()
    connector = await ensure_connector(db, charger, connector_no, default_status='Charging')
    tariff = await get_charger_tariff(db, charger)
    rate = float(tariff.selling_price) if tariff else 0.0

    # Map back to a CSMS-initiated RemoteStartTransaction session when awaiting StartTransaction.
    session = await db.scalar(
        select(ChargingSession)
        .where(
            ChargingSession.charger_id == charger.charger_id,
            ChargingSession.connector_no == connector_no,
            ChargingSession.id_tag == id_tag.strip(),
            ChargingSession.status.in_(['Starting', 'Authorized', 'PendingStart']),
        )
        .order_by(ChargingSession.id.desc())
    )

    tx_int = await next_ocpp_transaction_id(db)
    if session is None:
        session = ChargingSession(
            transaction_id=f'TXN-{tx_int}-{token_hex(2).upper()}',
            ocpp_transaction_id=tx_int,
            charger_id=charger.charger_id,
            connector_no=connector_no,
            station_id=charger.station_id,
            id_tag=id_tag.strip(),
            mobile=rfid_user.phone if rfid_user else '',
            rfid_user_id=rfid_user.id if rfid_user else None,
            tariff_id=tariff.id if tariff else None,
            tariff_rate_inr_per_kwh=rate,
            session_type='RFID' if rfid_user else 'OCPP',
            started_at=ts,
            meter_start_wh=float(meter_start_wh),
            latest_meter_wh=float(meter_start_wh),
            energy_kwh=0.0,
            duration_seconds=0,
            amount_inr=0.0,
            status='Charging',
            end_reason='',
            interrupted=False,
        )
        db.add(session)
    else:
        session.ocpp_transaction_id = tx_int
        session.rfid_user_id = rfid_user.id if rfid_user else session.rfid_user_id
        session.tariff_id = tariff.id if tariff else session.tariff_id
        session.tariff_rate_inr_per_kwh = rate or session.tariff_rate_inr_per_kwh
        session.started_at = ts
        session.meter_start_wh = float(meter_start_wh)
        session.latest_meter_wh = float(meter_start_wh)
        session.status = 'Charging'
        session.interrupted = False

    await db.flush()

    connector.status = 'Charging'
    connector.active_transaction_id = session.transaction_id
    connector.energy_wh = float(meter_start_wh)
    connector.last_status_at = ts
    charger.status = 'Charging'
    charger.last_communication = ts

    if rfid_user is not None:
        rfid_user.sessions_count = int(rfid_user.sessions_count or 0) + 1
        rfid_user.last_used_at = ts
        rfid_user.updated_at = ts

    await db.flush()
    return session, id_tag_info


async def record_meter_values(
    db: AsyncSession,
    charger: Charger,
    connector_no: int,
    ocpp_transaction_id: int | None,
    readings: list[ParsedMeterReading],
) -> tuple[list[TelemetrySample], ChargingSession | None]:
    """Persist MeterValues telemetry and update live charger/connector/session state."""
    connector = await ensure_connector(db, charger, max(1, connector_no), default_status='Charging') if connector_no >= 1 else None

    session: ChargingSession | None = None
    if ocpp_transaction_id is not None:
        session = await db.scalar(
            select(ChargingSession).where(ChargingSession.ocpp_transaction_id == ocpp_transaction_id)
        )
    if session is None and connector is not None and connector.active_transaction_id:
        session = await db.scalar(
            select(ChargingSession).where(ChargingSession.transaction_id == connector.active_transaction_id)
        )
    if session is None and connector_no >= 1:
        session = await db.scalar(
            select(ChargingSession)
            .where(
                ChargingSession.charger_id == charger.charger_id,
                ChargingSession.connector_no == connector_no,
                ChargingSession.status.in_(['Charging', 'Stopping', 'Interrupted']),
            )
            .order_by(ChargingSession.id.desc())
        )

    samples: list[TelemetrySample] = []
    for r in readings:
        import json
        sample = TelemetrySample(
            charger_id=charger.charger_id,
            connector_no=connector_no,
            transaction_id=session.transaction_id if session else '',
            timestamp=r.timestamp,
            voltage_v=r.voltage_v,
            current_a=r.current_a,
            power_kw=r.power_kw,
            energy_wh=r.energy_wh,
            soc_percent=r.soc_percent,
            temperature_c=r.temperature_c,
            raw_json=json.dumps(r.raw or {}),
        )
        db.add(sample)
        samples.append(sample)

        if r.voltage_v is not None:
            charger.latest_voltage_v = r.voltage_v
            if connector is not None:
                connector.voltage_v = r.voltage_v
        if r.current_a is not None:
            charger.latest_current_a = r.current_a
            if connector is not None:
                connector.current_a = r.current_a
        if r.power_kw is not None:
            charger.latest_power_kw = r.power_kw
            if connector is not None:
                connector.power_kw = r.power_kw
        if r.soc_percent is not None:
            charger.latest_soc_percent = r.soc_percent
            if connector is not None:
                connector.soc_percent = r.soc_percent
        if r.energy_wh is not None and connector is not None:
            connector.energy_wh = r.energy_wh

        if session is not None:
            if r.voltage_v is not None:
                session.latest_voltage_v = r.voltage_v
            if r.current_a is not None:
                session.latest_current_a = r.current_a
            if r.power_kw is not None:
                session.latest_power_kw = r.power_kw
                if r.power_kw > (session.peak_kw or 0):
                    session.peak_kw = round(r.power_kw, 3)
            if r.soc_percent is not None:
                if not session.soc_start:
                    session.soc_start = r.soc_percent
                session.soc_end = r.soc_percent
            if r.energy_wh is not None:
                session.latest_meter_wh = r.energy_wh
                energy_kwh = max(0.0, (r.energy_wh - (session.meter_start_wh or 0.0)) / 1000.0)
                session.energy_kwh = _round_decimal(energy_kwh, '0.001')
                if session.tariff_rate_inr_per_kwh and session.tariff_rate_inr_per_kwh > 0:
                    session.amount_inr = _round_decimal(session.energy_kwh * session.tariff_rate_inr_per_kwh, '0.01')
            session.duration_seconds = compute_duration_seconds(session.started_at, r.timestamp)
            session.last_meter_at = r.timestamp

    charger.last_communication = utc_now_iso()
    await db.flush()
    return samples, session


async def stop_session_from_ocpp(
    db: AsyncSession,
    charger: Charger,
    ocpp_transaction_id: int | None,
    meter_stop_wh: float | None,
    stopped_at: str | None = None,
    reason: str = 'Local',
    id_tag: str | None = None,
) -> tuple[ChargingSession | None, dict]:
    """Finalize a charging session on OCPP StopTransaction."""
    ts = stopped_at or utc_now_iso()
    id_tag_info: dict = {'status': 'Accepted'}
    if id_tag:
        id_tag_info, _ = await authorize_id_tag(db, id_tag, charger_id=charger.charger_id)

    session: ChargingSession | None = None
    if ocpp_transaction_id is not None:
        session = await db.scalar(
            select(ChargingSession).where(ChargingSession.ocpp_transaction_id == ocpp_transaction_id)
        )
    if session is None:
        session = await db.scalar(
            select(ChargingSession)
            .where(
                ChargingSession.charger_id == charger.charger_id,
                ChargingSession.status.in_(['Charging', 'Stopping', 'Interrupted']),
            )
            .order_by(ChargingSession.id.desc())
        )
    if session is None:
        return None, id_tag_info

    was_already_completed = session.status == 'Completed'
    prev_energy_kwh = float(session.energy_kwh or 0.0)

    final_wh = float(meter_stop_wh) if meter_stop_wh is not None else float(session.latest_meter_wh or session.meter_start_wh or 0.0)
    session.meter_stop_wh = final_wh
    session.latest_meter_wh = final_wh
    session.ended_at = ts
    session.stop_reason = reason or 'Local'
    session.end_reason = reason or 'Local'

    energy_kwh = max(0.0, (final_wh - float(session.meter_start_wh or 0.0)) / 1000.0)
    session.energy_kwh = _round_decimal(energy_kwh, '0.001')
    session.duration_seconds = compute_duration_seconds(session.started_at, ts)
    if session.tariff_rate_inr_per_kwh and session.tariff_rate_inr_per_kwh > 0:
        session.amount_inr = _round_decimal(session.energy_kwh * session.tariff_rate_inr_per_kwh, '0.01')

    if session.interrupted:
        session.recovered_at = ts
    session.interrupted = False
    session.status = 'Completed'
    session.latest_power_kw = 0.0

    delta_energy = max(0.0, session.energy_kwh - (prev_energy_kwh if was_already_completed else 0.0))
    if not was_already_completed:
        charger.total_energy_kwh = _round_decimal(float(charger.total_energy_kwh or 0.0) + session.energy_kwh, '0.001')
    elif delta_energy > 0:
        charger.total_energy_kwh = _round_decimal(float(charger.total_energy_kwh or 0.0) + delta_energy, '0.001')

    connector = await db.scalar(
        select(Connector).where(
            Connector.charger_id == charger.charger_id,
            Connector.connector_no == session.connector_no,
        )
    )
    if connector is not None:
        if connector.active_transaction_id == session.transaction_id:
            connector.active_transaction_id = ''
        connector.power_kw = 0.0
        connector.energy_wh = final_wh
        connector.last_status_at = ts

    if session.rfid_user_id and not was_already_completed:
        rfid_user = await db.get(RfidUser, session.rfid_user_id)
        if rfid_user is not None:
            rfid_user.total_energy_kwh = _round_decimal(float(rfid_user.total_energy_kwh or 0.0) + session.energy_kwh, '0.001')
            rfid_user.outstanding = _round_decimal(float(rfid_user.outstanding or 0.0) + session.amount_inr, '0.01')
            rfid_user.last_used_at = ts
            rfid_user.updated_at = ts

    charger.last_communication = ts
    await db.flush()
    return session, id_tag_info


async def mark_active_sessions_interrupted(db: AsyncSession, charger_id: str, reason: str = 'ChargerDisconnected') -> list[ChargingSession]:
    """Flag open sessions as interrupted when a charger drops off mid-charge."""
    sessions = (
        await db.scalars(
            select(ChargingSession).where(
                ChargingSession.charger_id == charger_id,
                ChargingSession.status.in_(['Charging', 'Stopping']),
            )
        )
    ).all()
    for session in sessions:
        session.interrupted = True
        session.status = 'Interrupted'
        session.end_reason = reason
    if sessions:
        await db.flush()
    return list(sessions)


async def recover_interrupted_session(
    db: AsyncSession,
    session: ChargingSession,
    meter_stop_wh: float | None = None,
    reason: str = 'OperatorRecovery',
) -> ChargingSession:
    """Operator recovery/finalization for an interrupted or orphaned charging session."""
    ts = utc_now_iso()
    charger = await db.scalar(select(Charger).where(Charger.charger_id == session.charger_id))
    final_wh = float(meter_stop_wh) if meter_stop_wh is not None else float(session.latest_meter_wh or session.meter_start_wh or 0.0)
    session.meter_stop_wh = final_wh
    session.latest_meter_wh = final_wh
    session.ended_at = ts
    session.recovered_at = ts
    session.interrupted = False
    session.stop_reason = reason
    session.end_reason = reason
    session.status = 'Completed'
    session.energy_kwh = _round_decimal(max(0.0, (final_wh - float(session.meter_start_wh or 0.0)) / 1000.0), '0.001')
    session.duration_seconds = compute_duration_seconds(session.started_at, ts)
    if session.tariff_rate_inr_per_kwh and session.tariff_rate_inr_per_kwh > 0:
        session.amount_inr = _round_decimal(session.energy_kwh * session.tariff_rate_inr_per_kwh, '0.01')
    session.latest_power_kw = 0.0

    if charger is not None:
        charger.total_energy_kwh = _round_decimal(float(charger.total_energy_kwh or 0.0) + session.energy_kwh, '0.001')
        connector = await db.scalar(
            select(Connector).where(
                Connector.charger_id == charger.charger_id,
                Connector.connector_no == session.connector_no,
            )
        )
        if connector is not None and connector.active_transaction_id == session.transaction_id:
            connector.active_transaction_id = ''
            connector.power_kw = 0.0
            connector.last_status_at = ts
            if not charger.is_online:
                connector.status = 'Offline'
            elif connector.status == 'Charging':
                connector.status = 'Available'

    if session.rfid_user_id:
        rfid_user = await db.get(RfidUser, session.rfid_user_id)
        if rfid_user is not None:
            rfid_user.total_energy_kwh = _round_decimal(float(rfid_user.total_energy_kwh or 0.0) + session.energy_kwh, '0.001')
            rfid_user.outstanding = _round_decimal(float(rfid_user.outstanding or 0.0) + session.amount_inr, '0.01')
            rfid_user.updated_at = ts

    await db.commit()
    await db.refresh(session)
    return session


def session_to_dict(s: ChargingSession) -> dict:
    return {
        'id': s.id,
        'session_id': s.transaction_id,
        'transaction_id': s.transaction_id,
        'ocpp_transaction_id': s.ocpp_transaction_id,
        'date_time': s.started_at,
        'started_at': s.started_at,
        'ended_at': s.ended_at,
        'charger_id': s.charger_id,
        'connector_no': s.connector_no,
        'station_id': s.station_id,
        'mobile': s.mobile,
        'id_tag': s.id_tag,
        'rfid_user_id': s.rfid_user_id,
        'meter_start_wh': s.meter_start_wh,
        'meter_stop_wh': s.meter_stop_wh,
        'latest_meter_wh': s.latest_meter_wh,
        'energy': round(float(s.energy_kwh or 0.0), 3),
        'energy_kwh': round(float(s.energy_kwh or 0.0), 3),
        'duration_seconds': int(s.duration_seconds or 0),
        'type': s.session_type,
        'amount': round(float(s.amount_inr or 0.0), 2),
        'amount_inr': round(float(s.amount_inr or 0.0), 2),
        'tariff_rate_inr_per_kwh': round(float(s.tariff_rate_inr_per_kwh or 0.0), 2),
        'soc_start': s.soc_start,
        'soc_end': s.soc_end,
        'peak_kw': s.peak_kw,
        'latest_power_kw': s.latest_power_kw,
        'latest_voltage_v': s.latest_voltage_v,
        'latest_current_a': s.latest_current_a,
        'last_meter_at': s.last_meter_at,
        'end_reason': s.end_reason or s.stop_reason,
        'stop_reason': s.stop_reason or s.end_reason,
        'status': s.status,
        'interrupted': bool(s.interrupted),
        'recovered_at': s.recovered_at,
        'roaming': bool(s.roaming),
        'roaming_partner': s.roaming_partner,
        'payment_network': s.payment_network,
    }

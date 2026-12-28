from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from ..core.database import Base


class Charger(Base):
    __tablename__ = 'chargers'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    station_id: Mapped[int] = mapped_column(ForeignKey('stations.id'), index=True)
    tariff_id: Mapped[int | None] = mapped_column(ForeignKey('tariffs.id'), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), default='Offline')
    is_online: Mapped[bool] = mapped_column(Boolean, default=False)
    availability: Mapped[str] = mapped_column(String(24), default='Operative')
    power_kw: Mapped[float] = mapped_column(Float, default=7.4)
    power_type: Mapped[str] = mapped_column(String(8), default='DC')
    connector_count: Mapped[int] = mapped_column(Integer, default=1)
    model: Mapped[str] = mapped_column(String(100), default='ChargeSetu')
    manufacturer: Mapped[str] = mapped_column(String(100), default='Chargesetu')
    serial_number: Mapped[str] = mapped_column(String(100), default='')
    charge_point_serial_number: Mapped[str] = mapped_column(String(100), default='')
    charge_box_serial_number: Mapped[str] = mapped_column(String(100), default='')
    iccid: Mapped[str] = mapped_column(String(64), default='')
    imsi: Mapped[str] = mapped_column(String(64), default='')
    meter_type: Mapped[str] = mapped_column(String(64), default='')
    meter_serial_number: Mapped[str] = mapped_column(String(64), default='')
    firmware_version: Mapped[str] = mapped_column(String(64), default='Not available')
    ocpp_protocol: Mapped[str] = mapped_column(String(24), default='ocpp1.6')
    heartbeat_interval: Mapped[int] = mapped_column(Integer, default=60)
    last_seen: Mapped[str] = mapped_column(String(40), default='')
    last_heartbeat: Mapped[str] = mapped_column(String(40), default='')
    last_communication: Mapped[str] = mapped_column(String(40), default='')
    total_energy_kwh: Mapped[float] = mapped_column(Float, default=0)
    latest_voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    latest_current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    latest_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    latest_soc_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    fault_code: Mapped[str] = mapped_column(String(64), default='NoError')
    vendor_error_code: Mapped[str] = mapped_column(String(80), default='')
    fault_info: Mapped[str] = mapped_column(Text, default='')
    configuration_json: Mapped[str] = mapped_column(Text, default='{}')
    auth_secret_hash: Mapped[str] = mapped_column(String(255), default='')
    auth_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    manufacturing_date: Mapped[str] = mapped_column(String(40), default='')
    warranty_period: Mapped[str] = mapped_column(String(80), default='')
    service_contact_number: Mapped[str] = mapped_column(String(40), default='')
    roaming_available: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default='')
    updated_at: Mapped[str] = mapped_column(String(40), default='')


class Connector(Base):
    __tablename__ = 'connectors'
    __table_args__ = (UniqueConstraint('charger_id', 'connector_no'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(ForeignKey('chargers.charger_id'), index=True)
    connector_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default='Unavailable')
    availability: Mapped[str] = mapped_column(String(24), default='Operative')
    connector_type: Mapped[str] = mapped_column(String(48), default='CCS2')
    current_type: Mapped[str] = mapped_column(String(8), default='DC')
    max_power_kw: Mapped[float] = mapped_column(Float, default=120)
    mac_address: Mapped[str] = mapped_column(String(32), default='No MAC')
    error_code: Mapped[str] = mapped_column(String(64), default='NoError')
    vendor_error_code: Mapped[str] = mapped_column(String(80), default='')
    info: Mapped[str] = mapped_column(Text, default='')
    active_transaction_id: Mapped[str] = mapped_column(String(80), default='')
    voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    soc_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    energy_wh: Mapped[float] = mapped_column(Float, default=0)
    last_status_at: Mapped[str] = mapped_column(String(40), default='')


class OcppLog(Base):
    __tablename__ = 'ocpp_logs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    timestamp: Mapped[str] = mapped_column(String(40), index=True)
    level: Mapped[str] = mapped_column(String(16), default='INFO')
    action: Mapped[str] = mapped_column(String(60), default='Heartbeat')
    direction: Mapped[str] = mapped_column(String(24), default='received')
    message_id: Mapped[str] = mapped_column(String(100), default='', index=True)
    frame_type: Mapped[str] = mapped_column(String(16), default='')
    status: Mapped[str] = mapped_column(String(40), default='')
    error_code: Mapped[str] = mapped_column(String(64), default='')
    error_description: Mapped[str] = mapped_column(Text, default='')
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message: Mapped[str] = mapped_column(Text, default='{}')


class StatusIncident(Base):
    __tablename__ = 'status_incidents'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    connector_no: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24))
    error_code: Mapped[str] = mapped_column(String(64), default='NoError')
    vendor_error_code: Mapped[str] = mapped_column(String(80), default='')
    info: Mapped[str] = mapped_column(Text, default='')
    started_at: Mapped[str] = mapped_column(String(40))
    ended_at: Mapped[str] = mapped_column(String(40), default='')
    duration: Mapped[str] = mapped_column(String(40), default='')
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


class FirmwareFile(Base):
    __tablename__ = 'firmware_files'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    filename: Mapped[str] = mapped_column(String(240))
    storage_path: Mapped[str] = mapped_column(Text, default='')
    manufacturer: Mapped[str] = mapped_column(String(120), default='')
    charger_model: Mapped[str] = mapped_column(String(120), default='')
    hardware_version: Mapped[str] = mapped_column(String(64), default='')
    firmware_version: Mapped[str] = mapped_column(String(64), default='')
    sha256_checksum: Mapped[str] = mapped_column(String(64), default='')
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    source_url: Mapped[str] = mapped_column(Text, default='')
    is_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(32), default='Uploaded')
    uploaded_at: Mapped[str] = mapped_column(String(40), default='')


class TelemetrySample(Base):
    __tablename__ = 'telemetry_samples'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(ForeignKey('chargers.charger_id'), index=True)
    connector_no: Mapped[int] = mapped_column(Integer, default=1)
    transaction_id: Mapped[str] = mapped_column(String(80), default='', index=True)
    timestamp: Mapped[str] = mapped_column(String(40), index=True)
    voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    energy_wh: Mapped[float | None] = mapped_column(Float, nullable=True)
    soc_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[str] = mapped_column(Text, default='{}')


class ChargerConnectionEvent(Base):
    __tablename__ = 'charger_connection_events'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    connection_id: Mapped[str] = mapped_column(String(64), default='', index=True)
    remote_address: Mapped[str] = mapped_column(String(120), default='')
    subprotocol: Mapped[str] = mapped_column(String(40), default='')
    close_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default='')
    connected_at: Mapped[str] = mapped_column(String(40), index=True)
    disconnected_at: Mapped[str] = mapped_column(String(40), default='')
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)


class OcppCommandRecord(Base):
    __tablename__ = 'ocpp_commands'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    charger_id: Mapped[str] = mapped_column(ForeignKey('chargers.charger_id'), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    request_json: Mapped[str] = mapped_column(Text, default='{}')
    status: Mapped[str] = mapped_column(String(40), default='Pending', index=True)
    response_json: Mapped[str] = mapped_column(Text, default='{}')
    error_code: Mapped[str] = mapped_column(String(64), default='')
    error_description: Mapped[str] = mapped_column(Text, default='')
    initiated_by: Mapped[str] = mapped_column(String(80), default='system')
    created_at: Mapped[str] = mapped_column(String(40), index=True)
    responded_at: Mapped[str] = mapped_column(String(40), default='')
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

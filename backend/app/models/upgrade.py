from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from ..core.database import Base


class EvVehicle(Base):
    __tablename__ = 'ev_vehicles'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    manufacturer: Mapped[str] = mapped_column(String(120), index=True)
    model: Mapped[str] = mapped_column(String(160), index=True)
    variant: Mapped[str] = mapped_column(String(180), default='')
    battery_variant: Mapped[str] = mapped_column(String(180), default='')
    connector_type: Mapped[str] = mapped_column(String(60), default='')
    current_type: Mapped[str] = mapped_column(String(20), default='')
    max_ac_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_dc_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_charge_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    battery_capacity_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    verified_at: Mapped[str] = mapped_column(String(40), default='')
    source_status: Mapped[str] = mapped_column(String(24), default='pending', index=True)
    approval_note: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[str] = mapped_column(String(40), default='')
    updated_at: Mapped[str] = mapped_column(String(40), default='')
    __table_args__ = (UniqueConstraint('manufacturer', 'model', 'variant', 'battery_variant', name='uq_ev_variant'),)


class EvVehicleVersion(Base):
    __tablename__ = 'ev_vehicle_versions'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey('ev_vehicles.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    snapshot_json: Mapped[str] = mapped_column(Text, default='{}')
    changed_by: Mapped[str] = mapped_column(String(120), default='system')
    change_note: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[str] = mapped_column(String(40), default='')


class EvSpecificationSource(Base):
    __tablename__ = 'ev_specification_sources'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey('ev_vehicles.id', ondelete='CASCADE'), index=True)
    source_url: Mapped[str] = mapped_column(Text)
    source_name: Mapped[str] = mapped_column(String(180), default='')
    source_version: Mapped[str] = mapped_column(String(100), default='')
    retrieved_at: Mapped[str] = mapped_column(String(40), default='')
    is_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    raw_excerpt: Mapped[str] = mapped_column(Text, default='')


class EvDataSyncSource(Base):
    __tablename__ = 'ev_data_sync_sources'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(180), unique=True)
    base_url: Mapped[str] = mapped_column(Text)
    is_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    last_synced_at: Mapped[str] = mapped_column(String(40), default='')
    last_sync_status: Mapped[str] = mapped_column(String(40), default='never')
    created_at: Mapped[str] = mapped_column(String(40), default='')


class EvDiscoveryRecord(Base):
    __tablename__ = 'ev_discovery_records'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey('ev_vehicles.id'), nullable=True, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default='{}')
    source_url: Mapped[str] = mapped_column(Text)
    source_version: Mapped[str] = mapped_column(String(100), default='')
    state: Mapped[str] = mapped_column(String(24), default='pending', index=True)
    conflict_reason: Mapped[str] = mapped_column(Text, default='')
    reviewed_by: Mapped[str] = mapped_column(String(120), default='')
    reviewed_at: Mapped[str] = mapped_column(String(40), default='')
    created_at: Mapped[str] = mapped_column(String(40), default='')


class ChargerCapability(Base):
    __tablename__ = 'charger_capabilities'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(ForeignKey('chargers.charger_id'), unique=True, index=True)
    ocpp_version: Mapped[str] = mapped_column(String(24), default='1.6J')
    hardware_version: Mapped[str] = mapped_column(String(64), default='')
    connector_count: Mapped[int] = mapped_column(Integer, default=1)
    simultaneous_guns_supported: Mapped[bool] = mapped_column(Boolean, default=False)
    smart_charging_supported: Mapped[bool] = mapped_column(Boolean, default=False)
    firmware_update_supported: Mapped[bool] = mapped_column(Boolean, default=False)
    supported_actions_json: Mapped[str] = mapped_column(Text, default='[]')
    cabinet_max_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    thermal_limit_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_source: Mapped[str] = mapped_column(Text, default='')
    configured_by: Mapped[str] = mapped_column(String(120), default='')
    updated_at: Mapped[str] = mapped_column(String(40), default='')


class PowerAllocation(Base):
    __tablename__ = 'power_allocations'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    connector_no: Mapped[int] = mapped_column(Integer)
    session_id: Mapped[str] = mapped_column(String(100), default='')
    requested_kw: Mapped[float] = mapped_column(Float, default=0)
    allocated_kw: Mapped[float] = mapped_column(Float, default=0)
    voltage_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    measured_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    telemetry_at: Mapped[str] = mapped_column(String(40), default='')
    telemetry_source: Mapped[str] = mapped_column(String(24), default='unknown')
    safety_state: Mapped[str] = mapped_column(String(40), default='safe')
    profile_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    profile_status: Mapped[str] = mapped_column(String(40), default='')
    profile_response_json: Mapped[str] = mapped_column(Text, default='{}')
    created_at: Mapped[str] = mapped_column(String(40), default='')


class FirmwareJob(Base):
    __tablename__ = 'firmware_jobs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    firmware_file_id: Mapped[int] = mapped_column(ForeignKey('firmware_files.id'), index=True)
    state: Mapped[str] = mapped_column(String(32), default='pending_approval', index=True)
    download_token: Mapped[str] = mapped_column(String(120), default='')
    download_url: Mapped[str] = mapped_column(Text, default='')
    scheduled_at: Mapped[str] = mapped_column(String(40), default='')
    approved_by: Mapped[str] = mapped_column(String(120), default='')
    requested_at: Mapped[str] = mapped_column(String(40), default='')
    started_at: Mapped[str] = mapped_column(String(40), default='')
    completed_at: Mapped[str] = mapped_column(String(40), default='')
    last_status: Mapped[str] = mapped_column(String(40), default='')
    error_detail: Mapped[str] = mapped_column(Text, default='')


class FirmwareStatusEvent(Base):
    __tablename__ = 'firmware_status_events'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey('firmware_jobs.id'), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(40))
    error_code: Mapped[str] = mapped_column(String(80), default='')
    received_at: Mapped[str] = mapped_column(String(40), default='')

"""OCPI 2.2.1 roaming database models (strictly decoupled from OCPP)."""
from sqlalchemy import Boolean, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from ..core.database import Base


class OcpiPartner(Base):
    __tablename__ = 'ocpi_partners'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(16), default='EMSP')  # CPO or EMSP
    country_code: Mapped[str] = mapped_column(String(4), default='IN')
    party_id: Mapped[str] = mapped_column(String(8), index=True)
    versions_url: Mapped[str] = mapped_column(Text, default='')
    token_hash: Mapped[str] = mapped_column(String(128), default='')
    outbound_token: Mapped[str] = mapped_column(String(255), default='')
    ocpi_version: Mapped[str] = mapped_column(String(16), default='2.2.1')
    status: Mapped[str] = mapped_column(String(24), default='PENDING')  # PENDING, REGISTERED, SUSPENDED
    interoperability_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    interoperability_note: Mapped[str] = mapped_column(Text, default='Interoperability tests not yet completed.')
    created_at: Mapped[str] = mapped_column(String(40), default='')
    updated_at: Mapped[str] = mapped_column(String(40), default='')


class OcpiToken(Base):
    __tablename__ = 'ocpi_tokens'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    country_code: Mapped[str] = mapped_column(String(4), default='IN')
    party_id: Mapped[str] = mapped_column(String(8), index=True)
    uid: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    token_type: Mapped[str] = mapped_column(String(24), default='RFID')  # RFID, APP_USER, AD_HOC_USER
    contract_id: Mapped[str] = mapped_column(String(64), default='')
    issuer: Mapped[str] = mapped_column(String(120), default='')
    valid: Mapped[bool] = mapped_column(Boolean, default=True)
    whitelist: Mapped[str] = mapped_column(String(24), default='ALLOWED')
    last_updated: Mapped[str] = mapped_column(String(40), default='')


class OcpiSession(Base):
    __tablename__ = 'ocpi_sessions'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocpi_session_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    country_code: Mapped[str] = mapped_column(String(4), default='IN')
    party_id: Mapped[str] = mapped_column(String(8), index=True)
    local_transaction_id: Mapped[str] = mapped_column(String(80), default='', index=True)
    location_id: Mapped[str] = mapped_column(String(64), default='')
    evse_uid: Mapped[str] = mapped_column(String(100), default='')
    connector_id: Mapped[str] = mapped_column(String(16), default='1')
    token_uid: Mapped[str] = mapped_column(String(64), default='')
    kwh: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8), default='INR')
    total_cost_excl_vat: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(24), default='PENDING')  # PENDING, ACTIVE, COMPLETED, INVALID
    start_date_time: Mapped[str] = mapped_column(String(40), default='')
    end_date_time: Mapped[str] = mapped_column(String(40), default='')
    last_updated: Mapped[str] = mapped_column(String(40), default='')


class OcpiCdr(Base):
    __tablename__ = 'ocpi_cdrs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cdr_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    country_code: Mapped[str] = mapped_column(String(4), default='IN')
    party_id: Mapped[str] = mapped_column(String(8), index=True)
    ocpi_session_id: Mapped[str] = mapped_column(String(64), default='', index=True)
    token_uid: Mapped[str] = mapped_column(String(64), default='')
    location_id: Mapped[str] = mapped_column(String(64), default='')
    evse_uid: Mapped[str] = mapped_column(String(100), default='')
    total_energy_kwh: Mapped[float] = mapped_column(Float, default=0.0)
    total_time_hours: Mapped[float] = mapped_column(Float, default=0.0)
    total_cost_excl_vat: Mapped[float] = mapped_column(Float, default=0.0)
    total_cost_incl_vat: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8), default='INR')
    start_date_time: Mapped[str] = mapped_column(String(40), default='')
    end_date_time: Mapped[str] = mapped_column(String(40), default='')
    last_updated: Mapped[str] = mapped_column(String(40), default='')

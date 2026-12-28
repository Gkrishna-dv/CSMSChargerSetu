"""Step 2 CSMS and OCPP management engine additive schema.

Revision ID: 0001_step2_csms_ocpp
Revises: None
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0001_step2_csms_ocpp'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_names(bind) -> set[str]:
    return set(sa.inspect(bind).get_table_names())


def _column_names(bind, table: str) -> set[str]:
    return {col['name'] for col in sa.inspect(bind).get_columns(table)}


def _add_if_missing(table: str, column: sa.Column, existing: set[str]) -> None:
    if column.name not in existing:
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(column)


def upgrade() -> None:
    bind = op.get_bind()
    # Ensure all base tables exist on a clean installation, preserving existing tables.
    from app.core.database import Base
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=bind)

    tables = _table_names(bind)

    if 'user_accounts' in tables:
        cols = _column_names(bind, 'user_accounts')
        _add_if_missing('user_accounts', sa.Column('permissions_json', sa.String(2000), server_default='[]', nullable=False), cols)

    if 'stations' in tables:
        cols = _column_names(bind, 'stations')
        _add_if_missing('stations', sa.Column('country', sa.String(64), server_default='India', nullable=False), cols)
        _add_if_missing('stations', sa.Column('timezone', sa.String(64), server_default='Asia/Kolkata', nullable=False), cols)
        _add_if_missing('stations', sa.Column('onsite_person_name', sa.String(120), server_default='', nullable=False), cols)
        _add_if_missing('stations', sa.Column('created_at', sa.String(40), server_default='', nullable=False), cols)
        _add_if_missing('stations', sa.Column('updated_at', sa.String(40), server_default='', nullable=False), cols)
        if 'partner_id' in cols:
            with op.batch_alter_table('stations') as batch_op:
                batch_op.alter_column('partner_id', existing_type=sa.Integer(), nullable=True)

    if 'chargers' in tables:
        cols = _column_names(bind, 'chargers')
        for col in [
            sa.Column('tariff_id', sa.Integer(), nullable=True),
            sa.Column('is_online', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('availability', sa.String(24), server_default='Operative', nullable=False),
            sa.Column('power_type', sa.String(8), server_default='DC', nullable=False),
            sa.Column('charge_point_serial_number', sa.String(100), server_default='', nullable=False),
            sa.Column('charge_box_serial_number', sa.String(100), server_default='', nullable=False),
            sa.Column('iccid', sa.String(64), server_default='', nullable=False),
            sa.Column('imsi', sa.String(64), server_default='', nullable=False),
            sa.Column('meter_type', sa.String(64), server_default='', nullable=False),
            sa.Column('meter_serial_number', sa.String(64), server_default='', nullable=False),
            sa.Column('ocpp_protocol', sa.String(24), server_default='ocpp1.6', nullable=False),
            sa.Column('heartbeat_interval', sa.Integer(), server_default='60', nullable=False),
            sa.Column('last_heartbeat', sa.String(40), server_default='', nullable=False),
            sa.Column('last_communication', sa.String(40), server_default='', nullable=False),
            sa.Column('latest_voltage_v', sa.Float(), nullable=True),
            sa.Column('latest_current_a', sa.Float(), nullable=True),
            sa.Column('latest_power_kw', sa.Float(), nullable=True),
            sa.Column('latest_soc_percent', sa.Float(), nullable=True),
            sa.Column('fault_code', sa.String(64), server_default='NoError', nullable=False),
            sa.Column('vendor_error_code', sa.String(80), server_default='', nullable=False),
            sa.Column('fault_info', sa.Text(), server_default='', nullable=False),
            sa.Column('configuration_json', sa.Text(), server_default='{}', nullable=False),
            sa.Column('auth_secret_hash', sa.String(255), server_default='', nullable=False),
            sa.Column('auth_enabled', sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column('manufacturing_date', sa.String(40), server_default='', nullable=False),
            sa.Column('warranty_period', sa.String(80), server_default='', nullable=False),
            sa.Column('service_contact_number', sa.String(40), server_default='', nullable=False),
            sa.Column('created_at', sa.String(40), server_default='', nullable=False),
            sa.Column('updated_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('chargers', col, cols)

    if 'connectors' in tables:
        cols = _column_names(bind, 'connectors')
        for col in [
            sa.Column('availability', sa.String(24), server_default='Operative', nullable=False),
            sa.Column('error_code', sa.String(64), server_default='NoError', nullable=False),
            sa.Column('vendor_error_code', sa.String(80), server_default='', nullable=False),
            sa.Column('info', sa.Text(), server_default='', nullable=False),
            sa.Column('active_transaction_id', sa.String(80), server_default='', nullable=False),
            sa.Column('voltage_v', sa.Float(), nullable=True),
            sa.Column('current_a', sa.Float(), nullable=True),
            sa.Column('power_kw', sa.Float(), nullable=True),
            sa.Column('soc_percent', sa.Float(), nullable=True),
            sa.Column('energy_wh', sa.Float(), server_default='0', nullable=False),
            sa.Column('last_status_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('connectors', col, cols)

    if 'ocpp_logs' in tables:
        cols = _column_names(bind, 'ocpp_logs')
        for col in [
            sa.Column('message_id', sa.String(100), server_default='', nullable=False),
            sa.Column('frame_type', sa.String(16), server_default='', nullable=False),
            sa.Column('status', sa.String(40), server_default='', nullable=False),
            sa.Column('error_code', sa.String(64), server_default='', nullable=False),
            sa.Column('error_description', sa.Text(), server_default='', nullable=False),
            sa.Column('duration_ms', sa.Integer(), nullable=True),
        ]:
            _add_if_missing('ocpp_logs', col, cols)

    if 'status_incidents' in tables:
        cols = _column_names(bind, 'status_incidents')
        for col in [
            sa.Column('connector_no', sa.Integer(), server_default='0', nullable=False),
            sa.Column('error_code', sa.String(64), server_default='NoError', nullable=False),
            sa.Column('vendor_error_code', sa.String(80), server_default='', nullable=False),
            sa.Column('info', sa.Text(), server_default='', nullable=False),
            sa.Column('resolved', sa.Boolean(), server_default=sa.false(), nullable=False),
        ]:
            _add_if_missing('status_incidents', col, cols)

    if 'charging_sessions' in tables:
        cols = _column_names(bind, 'charging_sessions')
        for col in [
            sa.Column('ocpp_transaction_id', sa.Integer(), nullable=True),
            sa.Column('connector_no', sa.Integer(), server_default='1', nullable=False),
            sa.Column('id_tag', sa.String(80), server_default='', nullable=False),
            sa.Column('rfid_user_id', sa.Integer(), nullable=True),
            sa.Column('tariff_id', sa.Integer(), nullable=True),
            sa.Column('tariff_rate_inr_per_kwh', sa.Float(), server_default='0', nullable=False),
            sa.Column('meter_start_wh', sa.Float(), server_default='0', nullable=False),
            sa.Column('meter_stop_wh', sa.Float(), nullable=True),
            sa.Column('latest_meter_wh', sa.Float(), server_default='0', nullable=False),
            sa.Column('duration_seconds', sa.Integer(), server_default='0', nullable=False),
            sa.Column('latest_power_kw', sa.Float(), nullable=True),
            sa.Column('latest_voltage_v', sa.Float(), nullable=True),
            sa.Column('latest_current_a', sa.Float(), nullable=True),
            sa.Column('last_meter_at', sa.String(40), server_default='', nullable=False),
            sa.Column('stop_reason', sa.String(80), server_default='', nullable=False),
            sa.Column('interrupted', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('recovered_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('charging_sessions', col, cols)

    if 'rfid_users' in tables:
        cols = _column_names(bind, 'rfid_users')
        for col in [
            sa.Column('parent_id_tag', sa.String(80), server_default='', nullable=False),
            sa.Column('customer_ref', sa.String(120), server_default='', nullable=False),
            sa.Column('email', sa.String(180), server_default='', nullable=False),
            sa.Column('blocked_reason', sa.String(240), server_default='', nullable=False),
            sa.Column('expiry_date', sa.String(40), server_default='', nullable=False),
            sa.Column('total_energy_kwh', sa.Float(), server_default='0', nullable=False),
            sa.Column('last_used_at', sa.String(40), server_default='', nullable=False),
            sa.Column('created_at', sa.String(40), server_default='', nullable=False),
            sa.Column('updated_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('rfid_users', col, cols)


def downgrade() -> None:
    # Step 2 migration is additive for backward compatibility.
    # Dropping historical telemetry/log tables is intentionally omitted unless explicitly requested.
    pass

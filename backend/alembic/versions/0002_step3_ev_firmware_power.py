"""Step 3 EV compatibility, firmware management, hardware capabilities, and power allocation.

Revision ID: 0002_step3_ev_firmware_power
Revises: 0001_step2_csms_ocpp
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0002_step3_ev_firmware_power'
down_revision: Union[str, None] = '0001_step2_csms_ocpp'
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
    from app.core.database import Base
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=bind)

    tables = _table_names(bind)

    if 'stations' in tables:
        cols = _column_names(bind, 'stations')
        _add_if_missing('stations', sa.Column('grid_limit_kw', sa.Float(), nullable=True), cols)

    if 'firmware_files' in tables:
        cols = _column_names(bind, 'firmware_files')
        for col in [
            sa.Column('storage_path', sa.Text(), server_default='', nullable=False),
            sa.Column('manufacturer', sa.String(120), server_default='', nullable=False),
            sa.Column('charger_model', sa.String(120), server_default='', nullable=False),
            sa.Column('hardware_version', sa.String(64), server_default='', nullable=False),
            sa.Column('firmware_version', sa.String(64), server_default='', nullable=False),
            sa.Column('sha256_checksum', sa.String(64), server_default='', nullable=False),
            sa.Column('file_size_bytes', sa.Integer(), server_default='0', nullable=False),
            sa.Column('source_url', sa.Text(), server_default='', nullable=False),
            sa.Column('is_authorized', sa.Boolean(), server_default=sa.false(), nullable=False),
        ]:
            _add_if_missing('firmware_files', col, cols)

    if 'ev_vehicles' in tables:
        cols = _column_names(bind, 'ev_vehicles')
        for col in [
            sa.Column('max_ac_power_kw', sa.Float(), nullable=True),
            sa.Column('max_dc_power_kw', sa.Float(), nullable=True),
            sa.Column('max_current_a', sa.Float(), nullable=True),
            sa.Column('version', sa.Integer(), server_default='1', nullable=False),
            sa.Column('verified_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('ev_vehicles', col, cols)

    if 'charger_capabilities' in tables:
        cols = _column_names(bind, 'charger_capabilities')
        for col in [
            sa.Column('ocpp_version', sa.String(24), server_default='1.6J', nullable=False),
            sa.Column('hardware_version', sa.String(64), server_default='', nullable=False),
            sa.Column('connector_count', sa.Integer(), server_default='1', nullable=False),
            sa.Column('firmware_update_supported', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('max_voltage_v', sa.Float(), nullable=True),
            sa.Column('max_current_a', sa.Float(), nullable=True),
        ]:
            _add_if_missing('charger_capabilities', col, cols)

    if 'power_allocations' in tables:
        cols = _column_names(bind, 'power_allocations')
        for col in [
            sa.Column('profile_applied', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('profile_status', sa.String(40), server_default='', nullable=False),
            sa.Column('profile_response_json', sa.Text(), server_default='{}', nullable=False),
        ]:
            _add_if_missing('power_allocations', col, cols)

    if 'firmware_jobs' in tables:
        cols = _column_names(bind, 'firmware_jobs')
        for col in [
            sa.Column('download_token', sa.String(120), server_default='', nullable=False),
            sa.Column('download_url', sa.Text(), server_default='', nullable=False),
        ]:
            _add_if_missing('firmware_jobs', col, cols)


def downgrade() -> None:
    pass

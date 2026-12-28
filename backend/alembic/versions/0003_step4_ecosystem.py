"""Step 4 customer experience, payments, wallets, WhatsApp, billing, partners, OCPI, and mobile auth.

Revision ID: 0003_step4_ecosystem
Revises: 0002_step3_ev_firmware_power
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0003_step4_ecosystem'
down_revision: Union[str, None] = '0002_step3_ev_firmware_power'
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

    if 'partners' in tables:
        cols = _column_names(bind, 'partners')
        for col in [
            sa.Column('commission_percent', sa.Float(), server_default='10', nullable=False),
            sa.Column('verification_status', sa.String(24), server_default='Pending', nullable=False),
            sa.Column('verified_by', sa.String(80), server_default='', nullable=False),
            sa.Column('verified_at', sa.String(40), server_default='', nullable=False),
            sa.Column('is_cpo', sa.Boolean(), server_default=sa.true(), nullable=False),
        ]:
            _add_if_missing('partners', col, cols)

    if 'tariffs' in tables:
        cols = _column_names(bind, 'tariffs')
        for col in [
            sa.Column('station_id', sa.Integer(), nullable=True),
            sa.Column('per_minute_rate', sa.Float(), server_default='0', nullable=False),
            sa.Column('session_fee', sa.Float(), server_default='0', nullable=False),
            sa.Column('idle_fee_per_min', sa.Float(), server_default='0', nullable=False),
            sa.Column('idle_grace_minutes', sa.Integer(), server_default='10', nullable=False),
        ]:
            _add_if_missing('tariffs', col, cols)

    if 'rfid_users' in tables:
        cols = _column_names(bind, 'rfid_users')
        _add_if_missing('rfid_users', sa.Column('customer_id', sa.Integer(), nullable=True), cols)

    if 'driver_wallets' in tables:
        cols = _column_names(bind, 'driver_wallets')
        for col in [
            sa.Column('customer_id', sa.Integer(), nullable=True),
            sa.Column('mobile', sa.String(32), server_default='', nullable=False),
            sa.Column('updated_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('driver_wallets', col, cols)

    if 'wallet_transactions' in tables:
        cols = _column_names(bind, 'wallet_transactions')
        for col in [
            sa.Column('balance_after', sa.Float(), server_default='0', nullable=False),
            sa.Column('note', sa.Text(), server_default='', nullable=False),
        ]:
            _add_if_missing('wallet_transactions', col, cols)

    if 'whatsapp_templates' in tables:
        cols = _column_names(bind, 'whatsapp_templates')
        _add_if_missing('whatsapp_templates', sa.Column('language', sa.String(16), server_default='en', nullable=False), cols)

    if 'message_logs' in tables:
        cols = _column_names(bind, 'message_logs')
        for col in [
            sa.Column('template_name', sa.String(120), server_default='', nullable=False),
            sa.Column('direction', sa.String(16), server_default='outbound', nullable=False),
            sa.Column('charger_id', sa.String(100), server_default='', nullable=False),
            sa.Column('session_id', sa.String(80), server_default='', nullable=False),
            sa.Column('provider_message_id', sa.String(120), server_default='', nullable=False),
            sa.Column('delivered', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('error_detail', sa.Text(), server_default='', nullable=False),
        ]:
            _add_if_missing('message_logs', col, cols)

    if 'payment_orders' in tables:
        cols = _column_names(bind, 'payment_orders')
        for col in [
            sa.Column('connector_no', sa.Integer(), server_default='1', nullable=False),
            sa.Column('customer_id', sa.Integer(), nullable=True),
            sa.Column('refunded_amount_inr', sa.Float(), server_default='0', nullable=False),
            sa.Column('gateway_provider', sa.String(32), server_default='razorpay', nullable=False),
            sa.Column('gateway_mode', sa.String(16), server_default='sandbox', nullable=False),
            sa.Column('gateway_order_id', sa.String(120), server_default='', nullable=False),
            sa.Column('gateway_payment_id', sa.String(120), server_default='', nullable=False),
            sa.Column('payment_link_url', sa.Text(), server_default='', nullable=False),
            sa.Column('verified_via', sa.String(32), server_default='', nullable=False),
            sa.Column('reconciled', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('session_access_token', sa.String(80), server_default='', nullable=False),
            sa.Column('verified_at', sa.String(40), server_default='', nullable=False),
        ]:
            _add_if_missing('payment_orders', col, cols)


def downgrade() -> None:
    pass

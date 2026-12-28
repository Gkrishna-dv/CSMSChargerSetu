from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from ..core.database import Base


class CustomerProfile(Base):
    __tablename__ = 'customer_profiles'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(140), default='')
    mobile: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(180), default='', index=True)
    password_hash: Mapped[str] = mapped_column(String(255), default='')
    vehicle_make: Mapped[str] = mapped_column(String(80), default='')
    vehicle_model: Mapped[str] = mapped_column(String(100), default='')
    status: Mapped[str] = mapped_column(String(24), default='Active')
    created_at: Mapped[str] = mapped_column(String(40), default='')
    updated_at: Mapped[str] = mapped_column(String(40), default='')


class CustomerAuthToken(Base):
    __tablename__ = 'customer_auth_tokens'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey('customer_profiles.id', ondelete='CASCADE'), index=True)
    expires_at: Mapped[str] = mapped_column(String(40), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default='')


class WhatsAppTemplate(Base):
    __tablename__ = 'whatsapp_templates'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(24), default='UTILITY')
    language: Mapped[str] = mapped_column(String(16), default='en')
    status: Mapped[str] = mapped_column(String(32), default='Pending review')
    body_preview: Mapped[str] = mapped_column(Text, default='')
    meta_note: Mapped[str] = mapped_column(String(120), default='')


class MessageLog(Base):
    __tablename__ = 'message_logs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipients: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    template_name: Mapped[str] = mapped_column(String(120), default='')
    direction: Mapped[str] = mapped_column(String(16), default='outbound')
    charger_id: Mapped[str] = mapped_column(String(100), default='')
    session_id: Mapped[str] = mapped_column(String(80), default='')
    provider_message_id: Mapped[str] = mapped_column(String(120), default='')
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    error_detail: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(40), default='not_configured')
    created_at: Mapped[str] = mapped_column(String(40), default='')


class DriverWallet(Base):
    __tablename__ = 'driver_wallets'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customer_profiles.id'), nullable=True, index=True)
    mobile: Mapped[str] = mapped_column(String(32), default='', index=True)
    driver_name: Mapped[str] = mapped_column(String(140), index=True)
    company: Mapped[str] = mapped_column(String(140), default='—')
    balance: Mapped[float] = mapped_column(Float, default=0)
    added_total: Mapped[float] = mapped_column(Float, default=0)
    spent_total: Mapped[float] = mapped_column(Float, default=0)
    refunded_total: Mapped[float] = mapped_column(Float, default=0)
    sessions_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[str] = mapped_column(String(40), default='')


class WalletTransaction(Base):
    __tablename__ = 'wallet_transactions'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey('driver_wallets.id'), index=True)
    transaction_type: Mapped[str] = mapped_column(String(24))  # credit, debit, refund
    amount: Mapped[float] = mapped_column(Float)
    balance_after: Mapped[float] = mapped_column(Float, default=0)
    note: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[str] = mapped_column(String(40), default='')
    reference: Mapped[str] = mapped_column(String(100), default='')


class PaymentOrder(Base):
    __tablename__ = 'payment_orders'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    charger_id: Mapped[str] = mapped_column(String(100), index=True)
    connector_no: Mapped[int] = mapped_column(Integer, default=1)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customer_profiles.id'), nullable=True, index=True)
    mobile: Mapped[str] = mapped_column(String(32), default='', index=True)
    billing_mode: Mapped[str] = mapped_column(String(16), default='amount')
    requested_value: Mapped[float] = mapped_column(Float, default=0)
    amount_inr: Mapped[float] = mapped_column(Float, default=0)
    refunded_amount_inr: Mapped[float] = mapped_column(Float, default=0)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=0)
    payment_method: Mapped[str] = mapped_column(String(32), default='UPI')
    payment_status: Mapped[str] = mapped_column(String(32), default='Created', index=True)
    gateway_provider: Mapped[str] = mapped_column(String(32), default='razorpay')
    gateway_mode: Mapped[str] = mapped_column(String(16), default='sandbox')
    gateway_order_id: Mapped[str] = mapped_column(String(120), default='', index=True)
    gateway_payment_id: Mapped[str] = mapped_column(String(120), default='')
    payment_link_url: Mapped[str] = mapped_column(Text, default='')
    verified_via: Mapped[str] = mapped_column(String(32), default='')
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False)
    roaming: Mapped[bool] = mapped_column(Boolean, default=False)
    roaming_partner: Mapped[str] = mapped_column(String(140), default='')
    payment_network: Mapped[str] = mapped_column(String(32), default='Direct')
    session_id: Mapped[str] = mapped_column(String(80), default='', index=True)
    session_access_token: Mapped[str] = mapped_column(String(80), default='')
    gateway_reference: Mapped[str] = mapped_column(String(120), default='')
    created_at: Mapped[str] = mapped_column(String(40), default='', index=True)
    verified_at: Mapped[str] = mapped_column(String(40), default='')


class PaymentRefund(Base):
    __tablename__ = 'payment_refunds'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    refund_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey('payment_orders.order_id'), index=True)
    amount_inr: Mapped[float] = mapped_column(Float, default=0)
    reason: Mapped[str] = mapped_column(Text, default='')
    destination: Mapped[str] = mapped_column(String(32), default='gateway')  # gateway or wallet
    gateway_refund_id: Mapped[str] = mapped_column(String(120), default='')
    status: Mapped[str] = mapped_column(String(32), default='Pending')  # Pending, Processed, Failed
    initiated_by: Mapped[str] = mapped_column(String(80), default='system')
    created_at: Mapped[str] = mapped_column(String(40), default='')
    processed_at: Mapped[str] = mapped_column(String(40), default='')


class TariffSchedule(Base):
    __tablename__ = 'tariff_schedules'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tariff_id: Mapped[int] = mapped_column(ForeignKey('tariffs.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(120))
    days_of_week: Mapped[str] = mapped_column(String(64), default='0,1,2,3,4,5,6')  # 0=Mon..6=Sun
    start_hour: Mapped[int] = mapped_column(Integer, default=0)
    end_hour: Mapped[int] = mapped_column(Integer, default=24)
    per_kwh_rate: Mapped[float] = mapped_column(Float, default=20.0)
    per_minute_rate: Mapped[float] = mapped_column(Float, default=0.0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class InvoiceRecord(Base):
    __tablename__ = 'invoices'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    session_id: Mapped[str] = mapped_column(String(80), index=True)
    order_id: Mapped[str] = mapped_column(String(80), default='')
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customer_profiles.id'), nullable=True, index=True)
    customer_mobile: Mapped[str] = mapped_column(String(32), default='')
    customer_name: Mapped[str] = mapped_column(String(140), default='')
    charger_id: Mapped[str] = mapped_column(String(100), default='')
    station_id: Mapped[int | None] = mapped_column(ForeignKey('stations.id'), nullable=True)
    energy_kwh: Mapped[float] = mapped_column(Float, default=0)
    duration_minutes: Mapped[float] = mapped_column(Float, default=0)
    idle_minutes: Mapped[float] = mapped_column(Float, default=0)
    energy_charge_inr: Mapped[float] = mapped_column(Float, default=0)
    time_charge_inr: Mapped[float] = mapped_column(Float, default=0)
    session_fee_inr: Mapped[float] = mapped_column(Float, default=0)
    idle_fee_inr: Mapped[float] = mapped_column(Float, default=0)
    subtotal_inr: Mapped[float] = mapped_column(Float, default=0)
    gst_percent: Mapped[float] = mapped_column(Float, default=18.0)
    cgst_inr: Mapped[float] = mapped_column(Float, default=0)
    sgst_inr: Mapped[float] = mapped_column(Float, default=0)
    tax_inr: Mapped[float] = mapped_column(Float, default=0)
    total_inr: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(24), default='Issued')
    issued_at: Mapped[str] = mapped_column(String(40), default='')


class PartnerSettlement(Base):
    __tablename__ = 'partner_settlements'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settlement_ref: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey('partners.id'), index=True)
    period_start: Mapped[str] = mapped_column(String(40), default='')
    period_end: Mapped[str] = mapped_column(String(40), default='')
    sessions_count: Mapped[int] = mapped_column(Integer, default=0)
    gross_revenue_inr: Mapped[float] = mapped_column(Float, default=0)
    commission_percent: Mapped[float] = mapped_column(Float, default=0)
    partner_share_inr: Mapped[float] = mapped_column(Float, default=0)
    platform_fee_inr: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(24), default='Pending')  # Pending, Approved, Paid
    payout_reference: Mapped[str] = mapped_column(String(120), default='')
    created_at: Mapped[str] = mapped_column(String(40), default='')
    paid_at: Mapped[str] = mapped_column(String(40), default='')

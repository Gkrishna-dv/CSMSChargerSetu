from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PartnerCreate(BaseModel):
    organisation_name: str = Field(min_length=2, max_length=180)
    email: str = Field(min_length=5, max_length=180)
    mobile: str = ''
    partner_type: str = 'Company'
    revenue_share: float = Field(default=30, ge=0, le=100)
    whatsapp_numbers: list[str] = Field(default_factory=list)
    beneficiary_name: str = ''
    account_number: str = ''
    ifsc: str = ''
    pan: str = ''
    gstin: str = ''


class StationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    partner_id: int | None = None
    address: str = ''
    city: str = ''
    state: str = ''
    country: str = 'India'
    postal_code: str = ''
    timezone: str = 'Asia/Kolkata'
    status: str = 'Active'
    operating_hours: str = '24 hours'
    amenities: str = '[]'
    documents: str = '[]'
    latitude: float = 0
    longitude: float = 0
    onsite_person_name: str = ''
    onsite_contact: str = ''
    emergency_contact: str = ''


class StationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    partner_id: int | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    postal_code: str | None = None
    timezone: str | None = None
    status: str | None = None
    operating_hours: str | None = None
    amenities: str | None = None
    documents: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    onsite_person_name: str | None = None
    onsite_contact: str | None = None
    emergency_contact: str | None = None


class ChargerCreate(BaseModel):
    charger_id: str = Field(min_length=2, max_length=100)
    station_id: int
    tariff_id: int | None = None
    power_kw: float = Field(default=7.4, gt=0)
    power_type: str = 'DC'
    connector_count: int = Field(default=1, ge=1, le=20)
    model: str = 'ChargeSetu'
    manufacturer: str = 'ChargerSetu'
    serial_number: str = ''
    firmware_version: str = 'Not available'
    heartbeat_interval: int = Field(default=60, ge=5, le=3600)
    roaming_available: bool = False
    auth_enabled: bool = True
    auth_secret: str | None = Field(default=None, max_length=200)
    manufacturing_date: str = ''
    warranty_period: str = ''
    service_contact_number: str = ''


class ChargerUpdate(BaseModel):
    station_id: int | None = None
    tariff_id: int | None = None
    status: str | None = None
    availability: str | None = None
    power_kw: float | None = Field(default=None, gt=0)
    power_type: str | None = None
    model: str | None = None
    manufacturer: str | None = None
    serial_number: str | None = None
    firmware_version: str | None = None
    heartbeat_interval: int | None = Field(default=None, ge=5, le=3600)
    roaming_available: bool | None = None
    auth_enabled: bool | None = None
    manufacturing_date: str | None = None
    warranty_period: str | None = None
    service_contact_number: str | None = None


class ChargerCredentialsUpdate(BaseModel):
    auth_enabled: bool = True
    secret: str | None = Field(default=None, max_length=200)
    clear_secret: bool = False


class ConnectorUpdate(BaseModel):
    connector_type: str | None = None
    current_type: str | None = None
    max_power_kw: float | None = Field(default=None, gt=0)
    mac_address: str | None = None
    availability: str | None = None


class OcppCommand(BaseModel):
    charger_id: str = Field(min_length=1, max_length=100)
    action: str = Field(min_length=1, max_length=64)
    payload: dict = Field(default_factory=dict)
    timeout: float | None = Field(default=None, ge=1, le=120)


class RemoteStartRequest(BaseModel):
    id_tag: str = Field(min_length=1, max_length=20)
    connector_id: int | None = Field(default=1, ge=1)
    timeout: float | None = Field(default=None, ge=1, le=120)


class RemoteStopRequest(BaseModel):
    transaction_id: int = Field(ge=0)
    timeout: float | None = Field(default=None, ge=1, le=120)


class ResetRequest(BaseModel):
    type: str = Field(default='Soft', pattern='^(Soft|Hard)$')
    timeout: float | None = Field(default=None, ge=1, le=120)


class UnlockConnectorRequest(BaseModel):
    connector_id: int = Field(ge=1)
    timeout: float | None = Field(default=None, ge=1, le=120)


class ChangeAvailabilityRequest(BaseModel):
    connector_id: int = Field(default=0, ge=0)
    type: str = Field(pattern='^(Operative|Inoperative)$')
    timeout: float | None = Field(default=None, ge=1, le=120)


class GetConfigurationRequest(BaseModel):
    keys: list[str] = Field(default_factory=list)
    timeout: float | None = Field(default=None, ge=1, le=120)


class ChangeConfigurationRequest(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    value: str = Field(max_length=500)
    timeout: float | None = Field(default=None, ge=1, le=120)


class TriggerMessageRequest(BaseModel):
    requested_message: str = Field(
        pattern='^(BootNotification|DiagnosticsStatusNotification|FirmwareStatusNotification|Heartbeat|MeterValues|StatusNotification)$'
    )
    connector_id: int | None = Field(default=None, ge=0)
    timeout: float | None = Field(default=None, ge=1, le=120)


class RfidCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tag: str = Field(min_length=1, max_length=20)
    parent_id_tag: str = Field(default='', max_length=20)
    customer_ref: str = Field(default='', max_length=120)
    user_type: str = Field(default='Individual', max_length=32)
    phone: str = Field(default='', max_length=32)
    email: str = Field(default='', max_length=180)
    company: str = Field(default='', max_length=120)
    status: str = Field(default='Active', pattern='^(Active|Blocked|Expired|Inactive)$')
    expiry_date: str = Field(default='', max_length=40)


class RfidUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id_tag: str | None = Field(default=None, max_length=20)
    customer_ref: str | None = Field(default=None, max_length=120)
    user_type: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=180)
    company: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, pattern='^(Active|Blocked|Expired|Inactive)$')
    blocked_reason: str | None = Field(default=None, max_length=240)
    expiry_date: str | None = Field(default=None, max_length=40)


class RfidBlockRequest(BaseModel):
    reason: str = Field(default='Blocked by operator', max_length=240)


class RfidAuthorizeRequest(BaseModel):
    id_tag: str = Field(min_length=1, max_length=80)
    charger_id: str | None = None


class SessionRecoverRequest(BaseModel):
    meter_stop_wh: float | None = Field(default=None, ge=0)
    reason: str = Field(default='OperatorRecovery', max_length=80)


class TariffCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    station_id: int | None = None
    selling_price: float = Field(default=29.5, ge=0)
    base_rate: float = Field(default=15.0, ge=0)
    electricity_rate: float = Field(default=10.0, ge=0)
    per_minute_rate: float = Field(default=0.0, ge=0)
    session_fee: float = Field(default=0.0, ge=0)
    idle_fee_per_min: float = Field(default=0.0, ge=0)
    idle_grace_minutes: int = Field(default=10, ge=0, le=240)
    gst_percent: float = Field(default=18.0, ge=0, le=100)
    charger_count: int = Field(default=0, ge=0)


class TariffUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    station_id: int | None = None
    selling_price: float | None = Field(default=None, ge=0)
    base_rate: float | None = Field(default=None, ge=0)
    electricity_rate: float | None = Field(default=None, ge=0)
    per_minute_rate: float | None = Field(default=None, ge=0)
    session_fee: float | None = Field(default=None, ge=0)
    idle_fee_per_min: float | None = Field(default=None, ge=0)
    idle_grace_minutes: int | None = Field(default=None, ge=0, le=240)
    gst_percent: float | None = Field(default=None, ge=0, le=100)


class PaymentOrderCreate(BaseModel):
    charger_id: str = Field(min_length=1, max_length=100)
    connector_no: int = Field(default=1, ge=1, le=20)
    mobile: str = Field(min_length=7, max_length=32)
    billing_mode: str = Field(pattern='^(amount|time)$')
    value: float = Field(gt=0, le=100000)
    payment_method: str = Field(
        default='UPI',
        pattern='^(UPI|Google Pay|PhonePe|Paytm|Paytm UPI|BHIM|Amazon Pay UPI|CRED UPI|Debit Card|Credit Card|Card|Net Banking|Wallet)$',
    )
    roaming: bool = False
    roaming_partner: str = Field(default='', max_length=140)
    payment_network: str = Field(default='Direct', pattern='^(Direct|OCPI Roaming)$')


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

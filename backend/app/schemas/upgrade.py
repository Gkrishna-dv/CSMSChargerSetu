from pydantic import BaseModel, Field


class EvVehicleCreate(BaseModel):
    manufacturer: str = Field(min_length=2, max_length=120)
    model: str = Field(min_length=1, max_length=160)
    variant: str = ''
    battery_variant: str = ''
    connector_type: str = ''
    current_type: str = ''
    max_ac_power_kw: float | None = Field(default=None, gt=0)
    max_dc_power_kw: float | None = Field(default=None, gt=0)
    max_charge_power_kw: float | None = Field(default=None, gt=0)
    battery_capacity_kwh: float | None = Field(default=None, gt=0)
    min_voltage_v: float | None = Field(default=None, gt=0)
    max_voltage_v: float | None = Field(default=None, gt=0)
    max_current_a: float | None = Field(default=None, gt=0)
    verified_at: str = ''
    source_url: str = ''
    source_name: str = ''
    source_version: str = ''
    is_authorized: bool = False


class EvVehicleUpdate(BaseModel):
    connector_type: str | None = None
    current_type: str | None = None
    max_ac_power_kw: float | None = Field(default=None, gt=0)
    max_dc_power_kw: float | None = Field(default=None, gt=0)
    max_charge_power_kw: float | None = Field(default=None, gt=0)
    battery_capacity_kwh: float | None = Field(default=None, gt=0)
    min_voltage_v: float | None = Field(default=None, gt=0)
    max_voltage_v: float | None = Field(default=None, gt=0)
    max_current_a: float | None = Field(default=None, gt=0)
    verified_at: str | None = None
    change_note: str = ''


class EvReviewPayload(BaseModel):
    decision: str = Field(pattern='^(approve|reject)$')
    note: str = ''


class EvCompatibilityCheckRequest(BaseModel):
    vehicle_id: int
    charger_id: str = Field(min_length=1, max_length=100)
    connector_no: int | None = Field(default=None, ge=1)


class EvSyncSourceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    base_url: str = Field(min_length=8)
    is_authorized: bool = False


class EvSyncSubmitRequest(BaseModel):
    source_id: int
    source_version: str = ''
    records: list[dict] = Field(min_length=1, max_length=200)


class DiscoveryCreate(BaseModel):
    manufacturer: str = Field(min_length=2, max_length=120)
    model: str = Field(min_length=1, max_length=160)
    variant: str = ''
    battery_variant: str = ''
    source_url: str = Field(min_length=8)
    source_version: str = ''
    payload: dict = Field(default_factory=dict)


class ReviewPayload(BaseModel):
    decision: str = Field(pattern='^(approve|reject)$')
    note: str = ''


class ChargerCapabilityUpdate(BaseModel):
    ocpp_version: str = Field(default='1.6J', max_length=24)
    hardware_version: str = Field(default='', max_length=64)
    connector_count: int = Field(default=1, ge=1, le=20)
    simultaneous_guns_supported: bool = False
    smart_charging_supported: bool = False
    firmware_update_supported: bool = False
    supported_actions: list[str] = Field(default_factory=list)
    cabinet_max_power_kw: float | None = Field(default=None, gt=0)
    max_voltage_v: float | None = Field(default=None, gt=0)
    max_current_a: float | None = Field(default=None, gt=0)
    thermal_limit_kw: float | None = Field(default=None, gt=0)
    verified_source: str = ''


class AllocationRequest(BaseModel):
    charger_id: str
    available_power_kw: float = Field(gt=0)
    site_limit_kw: float | None = Field(default=None, gt=0)
    thermal_limit_kw: float | None = Field(default=None, gt=0)
    stale_after_seconds: int = Field(default=15, ge=1, le=300)
    apply_ocpp_profiles: bool = True
    guns: list[dict] = Field(min_length=1, max_length=8)


class FirmwareJobCreate(BaseModel):
    firmware_file_id: int
    scheduled_at: str = ''
    base_download_url: str = ''


class FirmwareApproval(BaseModel):
    approved: bool
    note: str = ''
    base_download_url: str = ''

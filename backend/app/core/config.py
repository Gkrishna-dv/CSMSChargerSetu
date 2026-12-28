from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = 'ChargerSetu'
    app_version: str = '4.0.0'
    database_url: str = 'sqlite+aiosqlite:///./chargersetu.db'
    initial_admin_setup_token: str = ''
    ocpp_heartbeat_interval: int = 60
    ocpp_heartbeat_timeout_seconds: int = 180
    ocpp_command_timeout_seconds: float = 15.0
    ocpp_allow_unregistered: bool = False
    ocpp_require_secret: bool = False
    ocpp_log_buffer_size: int = 500
    ocpp_default_subprotocol: str = 'ocpp1.6'
    cookie_secure: bool = True
    cookie_samesite: str = 'lax'
    rate_limit_per_minute: int = 120
    firmware_storage_dir: str = ''
    log_level: str = 'INFO'
    gst_percent: float = 18.0
    payment_gateway_provider: str = 'razorpay'
    payment_gateway_mode: str = 'sandbox'
    payment_gateway_key_id: str = ''
    payment_gateway_key_secret: str = ''
    razorpay_webhook_secret: str = ''
    whatsapp_business_number: str = ''
    whatsapp_phone_number_id: str = ''
    whatsapp_api_url: str = 'https://graph.facebook.com/v21.0'
    whatsapp_access_token: str = ''
    whatsapp_verify_token: str = ''
    whatsapp_app_secret: str = ''
    ocpi_country_code: str = 'IN'
    ocpi_party_id: str = 'CST'
    ocpi_base_url: str = ''
    cors_origins: str = 'http://localhost:3000,http://127.0.0.1:3000'
    model_config = SettingsConfigDict(env_file='.env', extra='ignore', case_sensitive=False)

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(',') if origin.strip()]


settings = Settings()

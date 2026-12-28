from contextlib import asynccontextmanager
import logging
from pathlib import Path
from sqlalchemy import func, inspect, select, text

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.v1.auth import router as auth_router
from .api.v1.mobile import mobile_router
from .api.v1.public import payment_webhook_router, router as public_router
from .api.v1.router import api_router
from .api.v1.upgrade import public_upgrade_router
from .api.v1.whatsapp import whatsapp_webhook_router
from .ocpi.router import ocpi_protocol_router
from .core.config import settings
from .core.database import Base, SessionLocal, engine
from .core.middleware import SecurityAndRateLimitMiddleware
from .models import *  # noqa: F403 - imports all model metadata for create_all
from .ocpp.handlers import router as websocket_router
from .ocpp.manager import manager
from .services.payment_gateway import gateway_status
from .services.whatsapp_service import whatsapp_config_status

logging.basicConfig(
    level=getattr(logging, (settings.log_level or 'INFO').upper(), logging.INFO),
    format='%(asctime)s %(levelname)s %(name)s %(message)s',
)


def _add_columns(connection, table: str, additions: dict[str, str]) -> None:
    tables = set(inspect(connection).get_table_names())
    if table not in tables:
        return
    existing = {column['name'] for column in inspect(connection).get_columns(table)}
    for column, ddl in additions.items():
        if column not in existing:
            connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))


def _upgrade_legacy_schema(connection) -> None:
    """Safely apply additive columns to existing installations across SQL dialects."""
    _add_columns(connection, 'user_accounts', {
        'permissions_json': "VARCHAR(2000) DEFAULT '[]'",
    })

    _add_columns(connection, 'maintenance_tickets', {
        'complaint_id': "VARCHAR(40) DEFAULT ''",
        'customer_name': "VARCHAR(120) DEFAULT ''",
        'customer_phone': "VARCHAR(40) DEFAULT ''",
        'customer_email': "VARCHAR(180) DEFAULT ''",
        'charger_serial_number': "VARCHAR(120) DEFAULT ''",
        'charger_type': "VARCHAR(80) DEFAULT ''",
        'charger_details': "TEXT DEFAULT ''",
        'issue_category': "VARCHAR(100) DEFAULT ''",
        'complaint_date': "VARCHAR(40) DEFAULT ''",
        'repeat_issue': "VARCHAR(40) DEFAULT ''",
        'remarks': "TEXT DEFAULT ''",
        'attachment_type': "VARCHAR(40) DEFAULT ''",
        'attachment_name': "VARCHAR(255) DEFAULT ''",
    })

    _add_columns(connection, 'payment_orders', {
        'payment_method': "VARCHAR(32) DEFAULT 'UPI'",
        'roaming': 'BOOLEAN DEFAULT FALSE',
        'roaming_partner': "VARCHAR(140) DEFAULT ''",
        'payment_network': "VARCHAR(32) DEFAULT 'Direct'",
        'connector_no': 'INTEGER DEFAULT 1',
        'customer_id': 'INTEGER',
        'refunded_amount_inr': 'FLOAT DEFAULT 0',
        'gateway_provider': "VARCHAR(32) DEFAULT 'razorpay'",
        'gateway_mode': "VARCHAR(16) DEFAULT 'sandbox'",
        'gateway_order_id': "VARCHAR(120) DEFAULT ''",
        'gateway_payment_id': "VARCHAR(120) DEFAULT ''",
        'payment_link_url': "TEXT DEFAULT ''",
        'verified_via': "VARCHAR(32) DEFAULT ''",
        'reconciled': 'BOOLEAN DEFAULT FALSE',
        'session_access_token': "VARCHAR(80) DEFAULT ''",
        'verified_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'partners', {
        'commission_percent': 'FLOAT DEFAULT 10',
        'verification_status': "VARCHAR(24) DEFAULT 'Pending'",
        'verified_by': "VARCHAR(80) DEFAULT ''",
        'verified_at': "VARCHAR(40) DEFAULT ''",
        'is_cpo': 'BOOLEAN DEFAULT TRUE',
    })

    _add_columns(connection, 'tariffs', {
        'station_id': 'INTEGER',
        'per_minute_rate': 'FLOAT DEFAULT 0',
        'session_fee': 'FLOAT DEFAULT 0',
        'idle_fee_per_min': 'FLOAT DEFAULT 0',
        'idle_grace_minutes': 'INTEGER DEFAULT 10',
    })

    _add_columns(connection, 'driver_wallets', {
        'customer_id': 'INTEGER',
        'mobile': "VARCHAR(32) DEFAULT ''",
        'updated_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'wallet_transactions', {
        'balance_after': 'FLOAT DEFAULT 0',
        'note': "TEXT DEFAULT ''",
    })

    _add_columns(connection, 'whatsapp_templates', {
        'language': "VARCHAR(16) DEFAULT 'en'",
    })

    _add_columns(connection, 'message_logs', {
        'template_name': "VARCHAR(120) DEFAULT ''",
        'direction': "VARCHAR(16) DEFAULT 'outbound'",
        'charger_id': "VARCHAR(100) DEFAULT ''",
        'session_id': "VARCHAR(80) DEFAULT ''",
        'provider_message_id': "VARCHAR(120) DEFAULT ''",
        'delivered': 'BOOLEAN DEFAULT FALSE',
        'error_detail': "TEXT DEFAULT ''",
    })

    _add_columns(connection, 'rfid_users', {
        'customer_id': 'INTEGER',
    })

    _add_columns(connection, 'stations', {
        'country': "VARCHAR(64) DEFAULT 'India'",
        'timezone': "VARCHAR(64) DEFAULT 'Asia/Kolkata'",
        'onsite_person_name': "VARCHAR(120) DEFAULT ''",
        'grid_limit_kw': 'FLOAT',
        'created_at': "VARCHAR(40) DEFAULT ''",
        'updated_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'firmware_files', {
        'storage_path': "TEXT DEFAULT ''",
        'manufacturer': "VARCHAR(120) DEFAULT ''",
        'charger_model': "VARCHAR(120) DEFAULT ''",
        'hardware_version': "VARCHAR(64) DEFAULT ''",
        'firmware_version': "VARCHAR(64) DEFAULT ''",
        'sha256_checksum': "VARCHAR(64) DEFAULT ''",
        'file_size_bytes': 'INTEGER DEFAULT 0',
        'source_url': "TEXT DEFAULT ''",
        'is_authorized': 'BOOLEAN DEFAULT FALSE',
    })

    _add_columns(connection, 'ev_vehicles', {
        'max_ac_power_kw': 'FLOAT',
        'max_dc_power_kw': 'FLOAT',
        'max_current_a': 'FLOAT',
        'version': 'INTEGER DEFAULT 1',
        'verified_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'charger_capabilities', {
        'ocpp_version': "VARCHAR(24) DEFAULT '1.6J'",
        'hardware_version': "VARCHAR(64) DEFAULT ''",
        'connector_count': 'INTEGER DEFAULT 1',
        'firmware_update_supported': 'BOOLEAN DEFAULT FALSE',
        'max_voltage_v': 'FLOAT',
        'max_current_a': 'FLOAT',
    })

    _add_columns(connection, 'power_allocations', {
        'profile_applied': 'BOOLEAN DEFAULT FALSE',
        'profile_status': "VARCHAR(40) DEFAULT ''",
        'profile_response_json': "TEXT DEFAULT '{}'",
    })

    _add_columns(connection, 'firmware_jobs', {
        'download_token': "VARCHAR(120) DEFAULT ''",
        'download_url': "TEXT DEFAULT ''",
    })

    _add_columns(connection, 'chargers', {
        'tariff_id': 'INTEGER',
        'is_online': 'BOOLEAN DEFAULT FALSE',
        'availability': "VARCHAR(24) DEFAULT 'Operative'",
        'power_type': "VARCHAR(8) DEFAULT 'DC'",
        'charge_point_serial_number': "VARCHAR(100) DEFAULT ''",
        'charge_box_serial_number': "VARCHAR(100) DEFAULT ''",
        'iccid': "VARCHAR(64) DEFAULT ''",
        'imsi': "VARCHAR(64) DEFAULT ''",
        'meter_type': "VARCHAR(64) DEFAULT ''",
        'meter_serial_number': "VARCHAR(64) DEFAULT ''",
        'ocpp_protocol': "VARCHAR(24) DEFAULT 'ocpp1.6'",
        'heartbeat_interval': 'INTEGER DEFAULT 60',
        'last_heartbeat': "VARCHAR(40) DEFAULT ''",
        'last_communication': "VARCHAR(40) DEFAULT ''",
        'latest_voltage_v': 'FLOAT',
        'latest_current_a': 'FLOAT',
        'latest_power_kw': 'FLOAT',
        'latest_soc_percent': 'FLOAT',
        'fault_code': "VARCHAR(64) DEFAULT 'NoError'",
        'vendor_error_code': "VARCHAR(80) DEFAULT ''",
        'fault_info': "TEXT DEFAULT ''",
        'configuration_json': "TEXT DEFAULT '{}'",
        'auth_secret_hash': "VARCHAR(255) DEFAULT ''",
        'auth_enabled': 'BOOLEAN DEFAULT TRUE',
        'manufacturing_date': "VARCHAR(40) DEFAULT ''",
        'warranty_period': "VARCHAR(80) DEFAULT ''",
        'service_contact_number': "VARCHAR(40) DEFAULT ''",
        'created_at': "VARCHAR(40) DEFAULT ''",
        'updated_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'connectors', {
        'availability': "VARCHAR(24) DEFAULT 'Operative'",
        'error_code': "VARCHAR(64) DEFAULT 'NoError'",
        'vendor_error_code': "VARCHAR(80) DEFAULT ''",
        'info': "TEXT DEFAULT ''",
        'active_transaction_id': "VARCHAR(80) DEFAULT ''",
        'voltage_v': 'FLOAT',
        'current_a': 'FLOAT',
        'power_kw': 'FLOAT',
        'soc_percent': 'FLOAT',
        'energy_wh': 'FLOAT DEFAULT 0',
        'last_status_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'ocpp_logs', {
        'message_id': "VARCHAR(100) DEFAULT ''",
        'frame_type': "VARCHAR(16) DEFAULT ''",
        'status': "VARCHAR(40) DEFAULT ''",
        'error_code': "VARCHAR(64) DEFAULT ''",
        'error_description': "TEXT DEFAULT ''",
        'duration_ms': 'INTEGER',
    })

    _add_columns(connection, 'status_incidents', {
        'connector_no': 'INTEGER DEFAULT 0',
        'error_code': "VARCHAR(64) DEFAULT 'NoError'",
        'vendor_error_code': "VARCHAR(80) DEFAULT ''",
        'info': "TEXT DEFAULT ''",
        'resolved': 'BOOLEAN DEFAULT FALSE',
    })

    _add_columns(connection, 'charging_sessions', {
        'roaming_partner': "VARCHAR(140) DEFAULT ''",
        'payment_network': "VARCHAR(32) DEFAULT 'Direct'",
        'ocpp_transaction_id': 'INTEGER',
        'connector_no': 'INTEGER DEFAULT 1',
        'id_tag': "VARCHAR(80) DEFAULT ''",
        'rfid_user_id': 'INTEGER',
        'tariff_id': 'INTEGER',
        'tariff_rate_inr_per_kwh': 'FLOAT DEFAULT 0',
        'meter_start_wh': 'FLOAT DEFAULT 0',
        'meter_stop_wh': 'FLOAT',
        'latest_meter_wh': 'FLOAT DEFAULT 0',
        'duration_seconds': 'INTEGER DEFAULT 0',
        'latest_power_kw': 'FLOAT',
        'latest_voltage_v': 'FLOAT',
        'latest_current_a': 'FLOAT',
        'last_meter_at': "VARCHAR(40) DEFAULT ''",
        'stop_reason': "VARCHAR(80) DEFAULT ''",
        'interrupted': 'BOOLEAN DEFAULT FALSE',
        'recovered_at': "VARCHAR(40) DEFAULT ''",
    })

    _add_columns(connection, 'rfid_users', {
        'parent_id_tag': "VARCHAR(80) DEFAULT ''",
        'customer_ref': "VARCHAR(120) DEFAULT ''",
        'email': "VARCHAR(180) DEFAULT ''",
        'blocked_reason': "VARCHAR(240) DEFAULT ''",
        'expiry_date': "VARCHAR(40) DEFAULT ''",
        'total_energy_kwh': 'FLOAT DEFAULT 0',
        'last_used_at': "VARCHAR(40) DEFAULT ''",
        'created_at': "VARCHAR(40) DEFAULT ''",
        'updated_at': "VARCHAR(40) DEFAULT ''",
    })


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await connection.run_sync(_upgrade_legacy_schema)
    manager.start_watchdog()
    try:
        yield
    finally:
        await manager.stop_watchdog()
        await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description='ChargerSetu EV Charging Management System API',
    lifespan=lifespan,
)
app.add_middleware(SecurityAndRateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)
app.include_router(auth_router, prefix='/api/v1')
app.include_router(mobile_router, prefix='/api/v1')
app.include_router(public_router, prefix='/api/v1')
app.include_router(payment_webhook_router, prefix='/api/v1')
app.include_router(public_upgrade_router, prefix='/api/v1')
app.include_router(whatsapp_webhook_router, prefix='/api/v1')
app.include_router(api_router, prefix='/api/v1')
app.include_router(ocpi_protocol_router)
app.include_router(websocket_router)


@app.get('/health', tags=['system'])
@app.get('/_app/health', tags=['system'])
async def health():
    return {'status': 'ok', 'name': settings.app_name, 'version': settings.app_version}


@app.get('/health/ready', tags=['system'])
async def readiness():
    try:
        async with SessionLocal() as db:
            await db.execute(text('SELECT 1'))
            chargers_count = await db.scalar(select(func.count()).select_from(Charger)) or 0
            active_sessions = await db.scalar(
                select(func.count()).select_from(ChargingSession).where(ChargingSession.status.in_(['Charging', 'Stopping']))
            ) or 0
    except Exception as exc:
        return JSONResponse({'status': 'degraded', 'database': 'unavailable', 'detail': str(exc)}, status_code=503)
    return {
        'status': 'ready',
        'database': 'ok',
        'version': settings.app_version,
        'ocpp_connected_chargers': len(manager.chargers),
        'registered_chargers': chargers_count,
        'active_sessions': active_sessions,
        'payment_gateway_mode': gateway_status()['mode'],
        'whatsapp_configured': whatsapp_config_status()['configured'],
    }


@app.get('/metrics', tags=['system'])
async def runtime_metrics():
    return {
        'ocpp_connected_chargers': len(manager.chargers),
        'ocpp_pending_commands': len(manager.pending),
        'dashboard_ws_clients': len(manager.dashboard_clients),
        'ocpp_recent_events_buffered': len(manager.logs),
        'watchdog_running': bool(manager._watchdog_task and not manager._watchdog_task.done()),
    }


# The container serves the compiled SPA and API from one origin. Local Preview
# continues to use Vite's /api and /ws proxies.
_frontend_dist = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'
if _frontend_dist.is_dir():
    app.mount('/assets', StaticFiles(directory=_frontend_dist / 'assets', check_dir=False), name='frontend-assets')

    @app.get('/{full_path:path}', include_in_schema=False)
    async def frontend_fallback(full_path: str):
        candidate = (_frontend_dist / full_path).resolve()
        if candidate.is_file() and _frontend_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_frontend_dist / 'index.html')

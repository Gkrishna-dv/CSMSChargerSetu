# ChargerSetu Database Schema

ChargerSetu uses **SQLAlchemy 2.0 (async)** with **Alembic** migrations.
- **Production**: PostgreSQL 16 via `asyncpg` (`DATABASE_URL` rewritten automatically from `postgres://` or `postgresql://` to `postgresql+asyncpg://`).
- **Local Development / CI**: SQLite via `aiosqlite` with `PRAGMA foreign_keys=ON`.

## 1. Alembic Migration Chain

| Revision | Down Revision | Summary |
|---|---|---|
| `0001_step2_csms_ocpp` | `None` | Core CSMS & OCPP 1.6J tables, nullable `stations.partner_id`, `user_accounts.permissions_json`, `telemetry_samples`, `charger_connection_events`, `ocpp_commands`, extended `chargers`, `connectors`, `ocpp_logs`, `status_incidents`, `charging_sessions`, `rfid_users`. |
| `0002_step3_ev_firmware_power` | `0001_step2_csms_ocpp` | `stations.grid_limit_kw`, extended `ev_vehicles` + `ev_vehicle_versions` + `ev_data_sync_sources`, `firmware_files`, `firmware_jobs`, extended `charger_capabilities`, `power_allocation_logs`. |
| `0003_step4_ecosystem` | `0002_step3_ev_firmware_power` | `payment_orders`, `refund_records`, `wallet_transactions`, `tariff_schedules`, `invoice_records`, `customer_profiles`, `partner_settlements`, `whatsapp_messages`, `whatsapp_templates`, `ocpi_partners`, `ocpi_tokens`, `ocpi_cdrs`, extended `charging_sessions`, `partners`, `wallets`, `tariffs`. |

## 2. Core Tables by Domain

### 2.1 Identity & Access (`backend/app/models/auth.py`)
- **`user_accounts`**: `id`, `username` (unique), `full_name`, `password_hash` (Argon2), `role` (`admin` / `employee` / `partner`), `permissions_json`, `is_active`, `created_at`.
- **`user_sessions`**: `id`, `user_id` (FK), `token_hash`, `csrf_token`, `expires_at`, `created_at`.

### 2.2 Stations, Chargers & OCPP Telemetry (`station.py`, `charger.py`, `session.py`)
- **`stations`**: `id`, `name`, `city`, `address`, `latitude`, `longitude`, `grid_limit_kw`, `partner_id` (nullable FK → `partners.id`), `tariff_id` (nullable FK → `tariffs.id`), `status`, `created_at`.
- **`chargers`**: `id`, `charger_id` (unique OCPP identity), `station_id` (FK), `name`, `vendor`, `model`, `serial_number`, `firmware_version`, `power_kw`, `connector_count`, `ocpp_password_hash` (Argon2), `is_enabled`, `is_online`, `last_heartbeat`, `last_communication`, `configuration_json`, `tariff_id`.
- **`connectors`**: `id`, `charger_id` (FK), `connector_number`, `connector_type`, `max_power_kw`, `max_voltage_v`, `max_current_a`, `cable_limit_a`, `status`, `error_code`, `info`, `updated_at`.
- **`ocpp_logs`**: `id`, `charger_id`, `direction` (`IN`/`OUT`), `message_type` (`CALL`/`CALLRESULT`/`CALLERROR`), `message_id`, `action`, `payload_json`, `created_at`.
- **`ocpp_commands`**: `id`, `charger_id`, `action`, `message_id`, `request_json`, `response_json`, `status` (`pending`/`accepted`/`rejected`/`error`/`timeout`), `initiated_by`, `created_at`, `completed_at`.
- **`charger_connection_events`**: `id`, `charger_id`, `event_type` (`connected`/`disconnected`/`reconnected`/`heartbeat_timeout`/`auth_failed`), `remote_addr`, `details`, `created_at`.
- **`status_incidents`**: `id`, `charger_id`, `connector_number`, `error_code`, `status`, `info`, `resolved`, `resolved_at`, `created_at`.
- **`telemetry_samples`**: `id`, `charger_id`, `connector_number`, `session_id` (nullable FK), `voltage_v`, `current_a`, `power_kw`, `energy_kwh`, `soc_percent`, `temperature_c`, `sampled_at`.

### 2.3 Charging Sessions & RFID (`session.py`)
- **`charging_sessions`**: `id`, `ocpp_transaction_id` (unique monotonic int), `charger_id`, `connector_number`, `station_id`, `id_tag`, `customer_mobile`, `status` (`Starting`/`Active`/`Completed`/`Interrupted`/`Stopped`), `meter_start_wh`, `meter_stop_wh`, `energy_kwh`, `duration_minutes`, `idle_minutes`, `tariff_id`, `amount_inr`, `tax_inr`, `total_inr`, `payment_order_id`, `stop_reason`, `started_at`, `stopped_at`.
- **`rfid_users`**: `id`, `name`, `tag` (unique), `customer_id` (nullable FK), `mobile`, `status` (`Active`/`Blocked`/`Expired`), `expiry_date`, `created_at`.

### 2.4 EV Intelligence, Power Sharing & Firmware (`upgrade.py`)
- **`ev_vehicles`**: `id`, `manufacturer`, `model`, `variant`, `battery_variant`, `battery_capacity_kwh`, `connector_types`, `max_ac_power_kw`, `max_dc_power_kw`, `charging_voltage_v`, `max_current_a`, `data_source`, `source_status` (`pending`/`approved`/`rejected`), `version`, `verified_at`, `verified_by`.
- **`ev_vehicle_versions`**: Immutable audit snapshots of vehicle spec changes.
- **`ev_data_sync_sources`**: Authorized external specification sync feeds and staging records.
- **`charger_capabilities`**: `id`, `vendor`, `model`, `ocpp_version`, `hardware_version`, `connector_count`, `max_output_kw`, `max_voltage_v`, `max_current_a`, `smart_charging_supported`, `simultaneous_guns_supported`, `firmware_update_supported`, `supported_actions_json`.
- **`power_allocation_logs`**: `id`, `charger_id`, `station_grid_limit_kw`, `charger_limit_kw`, `inputs_json`, `allocations_json`, `remaining_kw`, `profile_sent`, `profile_applied`, `profile_status`, `created_at`.
- **`firmware_files`**: `id`, `manufacturer`, `charger_model`, `hardware_version`, `firmware_version`, `filename`, `storage_path`, `size_bytes`, `sha256_checksum`, `source_url`, `is_authorized_source`, `approval_status` (`pending`/`approved`/`rejected`), `approved_by`, `download_token`, `created_at`.
- **`firmware_jobs`**: `id`, `charger_id`, `firmware_file_id` (FK), `status` (`queued`/`dispatched`/`downloading`/`downloaded`/`installing`/`completed`/`failed`), `last_ocpp_status`, `error_message`, `created_at`, `updated_at`.

### 2.5 Payments, Wallets, Billing, Customers, Partners & OCPI (`commerce.py`, `partner.py`, `ocpi.py`)
- **`payment_orders`**: `id`, `order_ref` (unique), `gateway_order_id`, `gateway_payment_id`, `gateway_mode` (`sandbox`/`production`), `method` (`upi`/`gpay`/`phonepe`/`paytm`/`bhim`/`card`/`netbanking`/`wallet`), `charger_id`, `connector_number`, `customer_mobile`, `amount_inr`, `currency`, `status` (`created`/`verified`/`paid`/`failed`/`refunded`), `signature_verified`, `webhook_verified`, `session_id`, `created_at`.
- **`refund_records`**: `id`, `payment_order_id` (FK), `amount_inr`, `destination` (`wallet`/`gateway`), `status`, `reason`, `gateway_refund_id`, `created_at`.
- **`wallets` & `wallet_transactions`**: Customer wallet balances with atomic credit/debit/refund ledger rows.
- **`tariffs` & `tariff_schedules`**: Base per-kWh, per-minute, session fee, idle fee, grace period, GST percentage, plus time-of-day / day-of-week schedule overrides.
- **`invoice_records`**: Sequential GST invoices (`invoice_number`, subtotal, CGST, SGST, total, `session_id`, `customer_id`, `issued_at`).
- **`customer_profiles`**: Customer identity (`mobile` unique, `name`, `email`, `password_hash`, `vehicle_id`, `is_active`).
- **`partners` & `partner_settlements`**: CPO registration, `verification_status` (`pending`/`verified`/`rejected`), `password_hash` (Argon2), commission percentage, revenue share, payout settlement records.
- **`whatsapp_templates` & `whatsapp_messages`**: Template catalog and auditable Meta Cloud API delivery logs (`status`: `sent`/`failed`/`not_configured`).
- **`ocpi_partners`, `ocpi_tokens`, `ocpi_cdrs`**: Isolated OCPI 2.2.1 roaming tables decoupled from OCPP runtime tables.
- **`support_tickets` & `notification_settings`**: Complaint/ticket workflow and admin alert configuration.

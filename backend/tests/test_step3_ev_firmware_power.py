"""End-to-end test suite for Step 3: Power Allocation, EV Database, Firmware, and Hardware Capabilities."""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope='module')
def client():
    with TestClient(app, base_url='https://testserver') as c:
        yield c


@pytest.fixture(scope='module')
def admin_headers(client: TestClient) -> dict[str, str]:
    status = client.get('/api/v1/auth/status').json()
    if status.get('setup_required'):
        r = client.post(
            '/api/v1/auth/setup',
            json={
                'username': 'admin_step3',
                'full_name': 'Step 3 Admin',
                'password': 'StrongAdminPassword!123',
                'setup_code': 'test-setup-code-123456',
            },
        )
        assert r.status_code == 201, r.text
        return {'X-CSRF-Token': r.json()['csrf_token']}
    r = client.post('/api/v1/auth/login', json={'username': 'admin_test', 'password': 'StrongAdminPassword!123'})
    assert r.status_code == 200, r.text
    return {'X-CSRF-Token': r.json()['csrf_token']}


def test_step3_setup_chargers_and_capabilities(client: TestClient, admin_headers: dict[str, str]):
    st = client.post(
        '/api/v1/stations',
        headers=admin_headers,
        json={'name': 'Step3 Fast Hub', 'city': 'Ahmedabad', 'latitude': 23.03, 'longitude': 72.58},
    )
    assert st.status_code == 201, st.text
    station_id = st.json()['id']

    # Dual-gun 120 kW charger with smart charging & firmware update
    c_dual = client.post(
        '/api/v1/chargers',
        headers=admin_headers,
        json={
            'charger_id': 'CS-120-DUAL',
            'station_id': station_id,
            'power_kw': 120,
            'power_type': 'DC',
            'connector_count': 2,
            'model': 'Hyper120',
            'manufacturer': 'ChargerSetu',
        },
    )
    assert c_dual.status_code == 201, c_dual.text

    cap_dual = client.put(
        '/api/v1/upgrade/chargers/CS-120-DUAL/capability',
        headers=admin_headers,
        json={
            'ocpp_version': '1.6J',
            'hardware_version': 'HW-120-V2',
            'connector_count': 2,
            'simultaneous_guns_supported': True,
            'smart_charging_supported': True,
            'firmware_update_supported': True,
            'supported_actions': ['SetChargingProfile', 'UpdateFirmware', 'RemoteStartTransaction', 'RemoteStopTransaction'],
            'cabinet_max_power_kw': 120,
            'max_voltage_v': 1000,
            'max_current_a': 250,
            'thermal_limit_kw': 120,
            'verified_source': 'OEM-Datasheet-v2',
        },
    )
    assert cap_dual.status_code == 200, cap_dual.text

    # Single-gun / restricted charger (no simultaneous dual-gun, no smart charging, no firmware update)
    c_single = client.post(
        '/api/v1/chargers',
        headers=admin_headers,
        json={
            'charger_id': 'CS-SINGLE-60',
            'station_id': station_id,
            'power_kw': 60,
            'power_type': 'DC',
            'connector_count': 2,
            'model': 'Single60',
            'manufacturer': 'ChargerSetu',
        },
    )
    assert c_single.status_code == 201, c_single.text

    cap_single = client.put(
        '/api/v1/upgrade/chargers/CS-SINGLE-60/capability',
        headers=admin_headers,
        json={
            'ocpp_version': '1.6J',
            'connector_count': 2,
            'simultaneous_guns_supported': False,
            'smart_charging_supported': False,
            'firmware_update_supported': False,
            'supported_actions': ['RemoteStartTransaction', 'RemoteStopTransaction'],
            'cabinet_max_power_kw': 60,
            'max_voltage_v': 500,
            'max_current_a': 150,
        },
    )
    assert cap_single.status_code == 200

    # Capability restriction check on /ocpp/execute
    blocked_sc = client.post(
        '/api/v1/ocpp/execute',
        headers=admin_headers,
        json={'charger_id': 'CS-SINGLE-60', 'action': 'SetChargingProfile', 'payload': {'connectorId': 1, 'csChargingProfiles': {}}},
    )
    assert blocked_sc.status_code == 409


def test_dual_gun_power_allocation_and_ocpp_profiles(client: TestClient, admin_headers: dict[str, str]):
    now_iso = datetime.now(timezone.utc).isoformat()
    stale_iso = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()

    # 1. Connect CS-120-DUAL and start two simultaneous charging sessions
    with client.websocket_connect('/ws/ocpp/CS-120-DUAL', subprotocols=['ocpp1.6']) as ws:
        # Register an RFID tag first
        client.post('/api/v1/rfid', headers=admin_headers, json={'name': 'Dual Driver', 'tag': 'DUAL-TAG-1'})

        ws.send_text(json.dumps([2, 's1', 'StartTransaction', {'connectorId': 1, 'idTag': 'DUAL-TAG-1', 'meterStart': 0, 'timestamp': now_iso}]))
        r1 = json.loads(ws.receive_text())
        tx1 = r1[2]['transactionId']
        assert tx1 > 0

        ws.send_text(json.dumps([2, 's2', 'StartTransaction', {'connectorId': 2, 'idTag': 'DUAL-TAG-1', 'meterStart': 0, 'timestamp': now_iso}]))
        r2 = json.loads(ws.receive_text())
        tx2 = r2[2]['transactionId']
        assert tx2 > 0 and tx2 != tx1

        # Exact prompt example: 120 kW total, Vehicle A = 60 kW, Vehicle B = 40 kW -> A=60, B=40, Remaining=20
        # And charger confirms both SetChargingProfile calls!
        holder: dict = {}

        def _post_alloc(payload: dict):
            holder['resp'] = client.post('/api/v1/upgrade/power-allocation/calculate', headers=admin_headers, json=payload).json()

        req_payload = {
            'charger_id': 'CS-120-DUAL',
            'available_power_kw': 120,
            'apply_ocpp_profiles': True,
            'guns': [
                {'connector_no': 1, 'ocpp_transaction_id': tx1, 'requested_kw': 60, 'vehicle_limit_kw': 60, 'max_power_kw': 120, 'cable_limit_kw': 120, 'voltage_v': 400, 'vehicle_max_current_a': 200, 'priority': 2, 'telemetry_at': now_iso},
                {'connector_no': 2, 'ocpp_transaction_id': tx2, 'requested_kw': 40, 'vehicle_limit_kw': 40, 'max_power_kw': 120, 'cable_limit_kw': 120, 'voltage_v': 400, 'vehicle_max_current_a': 150, 'priority': 1, 'telemetry_at': now_iso},
            ],
        }
        t = threading.Thread(target=_post_alloc, args=(req_payload,))
        t.start()
        for _ in range(2):
            call = json.loads(ws.receive_text())
            assert call[0] == 2 and call[2] == 'SetChargingProfile'
            ws.send_text(json.dumps([3, call[1], {'status': 'Accepted'}]))
        t.join(timeout=5)

        res = holder['resp']
        assert res['state'] == 'allocated'
        assert res['remaining_kw'] == 20.0
        a1 = next(x for x in res['allocations'] if x['connector_no'] == 1)
        a2 = next(x for x in res['allocations'] if x['connector_no'] == 2)
        assert a1['allocated_kw'] == 60.0 and a1['profile_applied'] is True
        assert a2['allocated_kw'] == 40.0 and a2['profile_applied'] is True

        # 2. Different vehicle requirements exceeding 120 kW + thermal/site limit (90 kW site limit)
        res_limit = client.post(
            '/api/v1/upgrade/power-allocation/calculate',
            headers=admin_headers,
            json={
                'charger_id': 'CS-120-DUAL',
                'available_power_kw': 120,
                'site_limit_kw': 90,
                'apply_ocpp_profiles': False,
                'guns': [
                    {'connector_no': 1, 'requested_kw': 70, 'vehicle_limit_kw': 70, 'priority': 2, 'telemetry_at': now_iso},
                    {'connector_no': 2, 'requested_kw': 50, 'vehicle_limit_kw': 50, 'priority': 1, 'telemetry_at': now_iso},
                ],
            },
        ).json()
        assert res_limit['budget_kw'] == 90.0
        assert res_limit['remaining_kw'] == 0.0
        assert next(x for x in res_limit['allocations'] if x['connector_no'] == 1)['allocated_kw'] == 70.0
        assert next(x for x in res_limit['allocations'] if x['connector_no'] == 2)['allocated_kw'] == 20.0

    # 3. Stale telemetry blocked (0 kW)
    res_stale = client.post(
        '/api/v1/upgrade/power-allocation/calculate',
        headers=admin_headers,
        json={
            'charger_id': 'CS-120-DUAL',
            'available_power_kw': 120,
            'stale_after_seconds': 15,
            'apply_ocpp_profiles': False,
            'guns': [
                {'connector_no': 1, 'requested_kw': 60, 'telemetry_at': stale_iso},
                {'connector_no': 2, 'requested_kw': 40, 'telemetry_at': now_iso},
            ],
        },
    ).json()
    s1 = next(x for x in res_stale['allocations'] if x['connector_no'] == 1)
    s2 = next(x for x in res_stale['allocations'] if x['connector_no'] == 2)
    assert s1['allocated_kw'] == 0.0 and s1['safety_state'] == 'blocked_stale_telemetry'
    assert s2['allocated_kw'] == 40.0 and s2['safety_state'] == 'safe'

    # 4. Unsupported dual-gun hardware blocked
    res_unsup = client.post(
        '/api/v1/upgrade/power-allocation/calculate',
        headers=admin_headers,
        json={
            'charger_id': 'CS-SINGLE-60',
            'available_power_kw': 60,
            'apply_ocpp_profiles': False,
            'guns': [
                {'connector_no': 1, 'requested_kw': 30, 'telemetry_at': now_iso},
                {'connector_no': 2, 'requested_kw': 30, 'telemetry_at': now_iso},
            ],
        },
    ).json()
    assert res_unsup['state'] == 'unsupported_dual_gun'
    assert all(x['allocated_kw'] == 0.0 and x['safety_state'] == 'blocked_unsupported_hardware' for x in res_unsup['allocations'])


def test_ev_database_compatibility_and_authorized_sync(client: TestClient, admin_headers: dict[str, str]):
    # Register EV variant
    ev = client.post(
        '/api/v1/upgrade/ev-compatibility',
        headers=admin_headers,
        json={
            'manufacturer': 'Tata Motors',
            'model': 'Nexon EV',
            'variant': 'LR',
            'battery_variant': '40.5 kWh',
            'connector_type': 'CCS2',
            'current_type': 'DC',
            'max_ac_power_kw': 7.2,
            'max_dc_power_kw': 50.0,
            'max_charge_power_kw': 50.0,
            'battery_capacity_kwh': 40.5,
            'min_voltage_v': 300,
            'max_voltage_v': 450,
            'max_current_a': 125,
            'verified_at': '2026-12-01',
            'source_url': 'https://ev.tatamotors.com/spec',
            'is_authorized': True,
        },
    )
    assert ev.status_code == 201, ev.text
    ev_id = ev.json()['id']

    # Duplicate detection
    dup = client.post(
        '/api/v1/upgrade/ev-compatibility',
        headers=admin_headers,
        json={'manufacturer': 'Tata Motors', 'model': 'Nexon EV', 'variant': 'LR', 'battery_variant': '40.5 kWh'},
    )
    assert dup.status_code == 409

    # Search & manufacturer filter
    found = client.get('/api/v1/upgrade/ev-compatibility?manufacturer=Tata&search=Nexon').json()
    assert len(found) == 1 and found[0]['max_dc_power_kw'] == 50.0

    # Compatibility check against CS-120-DUAL (CCS2 DC 120 kW, max 1000 V) -> compatible, capped at 50 kW
    compat = client.post(
        '/api/v1/upgrade/ev-compatibility/check',
        headers=admin_headers,
        json={'vehicle_id': ev_id, 'charger_id': 'CS-120-DUAL', 'connector_no': 1},
    ).json()
    assert compat['compatible'] is True
    assert compat['effective_max_power_kw'] == 50.0

    # Register high-voltage 800V vehicle -> incompatible with 500V-max CS-SINGLE-60
    ev800 = client.post(
        '/api/v1/upgrade/ev-compatibility',
        headers=admin_headers,
        json={
            'manufacturer': 'Porsche',
            'model': 'Taycan',
            'variant': '4S',
            'connector_type': 'CCS2',
            'current_type': 'DC',
            'max_dc_power_kw': 270.0,
            'min_voltage_v': 610,
            'max_voltage_v': 835,
            'is_authorized': True,
        },
    ).json()
    incompat = client.post(
        '/api/v1/upgrade/ev-compatibility/check',
        headers=admin_headers,
        json={'vehicle_id': ev800['id'], 'charger_id': 'CS-SINGLE-60', 'connector_no': 1},
    ).json()
    assert incompat['compatible'] is False
    assert any('Voltage mismatch' in r for r in incompat['reasons'])

    # Version history check
    client.put(f'/api/v1/upgrade/ev-compatibility/{ev_id}', headers=admin_headers, json={'max_dc_power_kw': 55.0, 'change_note': 'Updated spec'})
    hist = client.get(f'/api/v1/upgrade/ev-compatibility/{ev_id}/versions').json()
    assert len(hist['versions']) >= 2 and hist['vehicle']['version'] == 2

    # Authorized vs Unauthorized data source sync
    unauth_src = client.post('/api/v1/upgrade/ev-sources', headers=admin_headers, json={'name': 'Unverified Feed', 'base_url': 'https://unverified.example', 'is_authorized': False}).json()
    rej = client.post('/api/v1/upgrade/ev-sources/sync', headers=admin_headers, json={'source_id': unauth_src['id'], 'records': [{'manufacturer': 'X', 'model': 'Y'}]})
    assert rej.status_code == 403


def test_firmware_validation_jobs_and_status_notifications(client: TestClient, admin_headers: dict[str, str]):
    payload_bytes = b'CHARGERSETU-FW-IMAGE-V3.4.0-BINARY-DATA'
    good_sha = hashlib.sha256(payload_bytes).hexdigest()

    # 1. Invalid extension rejected
    bad_ext = client.post(
        '/api/v1/upgrade/chargers/CS-120-DUAL/firmware-files',
        headers=admin_headers,
        files={'file': ('malware.exe', payload_bytes, 'application/octet-stream')},
        data={'is_authorized': 'true'},
    )
    assert bad_ext.status_code == 422

    # 2. Checksum mismatch rejected
    bad_sha = client.post(
        '/api/v1/upgrade/chargers/CS-120-DUAL/firmware-files',
        headers=admin_headers,
        files={'file': ('hyper120_3.4.0.bin', payload_bytes, 'application/octet-stream')},
        data={'expected_sha256': '0' * 64, 'is_authorized': 'true'},
    )
    assert bad_sha.status_code == 422

    # 3. Valid authorized firmware upload
    fw_ok = client.post(
        '/api/v1/upgrade/chargers/CS-120-DUAL/firmware-files',
        headers=admin_headers,
        files={'file': ('hyper120_3.4.0.bin', payload_bytes, 'application/octet-stream')},
        data={
            'manufacturer': 'ChargerSetu',
            'charger_model': 'Hyper120',
            'hardware_version': 'HW-120-V2',
            'firmware_version': '3.4.0',
            'expected_sha256': good_sha,
            'is_authorized': 'true',
        },
    )
    assert fw_ok.status_code == 201, fw_ok.text
    fw_id = fw_ok.json()['id']

    # 4. Capability restriction: CS-SINGLE-60 does not support firmware updates -> 409
    fw_single = client.post(
        '/api/v1/upgrade/chargers/CS-SINGLE-60/firmware-files',
        headers=admin_headers,
        files={'file': ('single_1.0.bin', payload_bytes, 'application/octet-stream')},
        data={'is_authorized': 'true'},
    ).json()
    job_blocked = client.post(
        '/api/v1/upgrade/chargers/CS-SINGLE-60/firmware-jobs',
        headers=admin_headers,
        json={'firmware_file_id': fw_single['id']},
    )
    assert job_blocked.status_code == 409

    # 5. Create valid firmware job on CS-120-DUAL
    job_res = client.post(
        '/api/v1/upgrade/chargers/CS-120-DUAL/firmware-jobs',
        headers=admin_headers,
        json={'firmware_file_id': fw_id},
    )
    assert job_res.status_code == 201, job_res.text
    job_id = job_res.json()['id']

    # 6. Approve & dispatch UpdateFirmware over live WebSocket, verify secure download URL, and track FirmwareStatusNotification
    with client.websocket_connect('/ws/ocpp/CS-120-DUAL', subprotocols=['ocpp1.6']) as ws:
        holder: dict = {}

        def _approve():
            holder['resp'] = client.post(
                f'/api/v1/upgrade/firmware-jobs/{job_id}/approve',
                headers=admin_headers,
                json={'approved': True},
            ).json()

        t = threading.Thread(target=_approve)
        t.start()
        call = json.loads(ws.receive_text())
        assert call[0] == 2 and call[2] == 'UpdateFirmware'
        download_url = call[3]['location']
        assert f'/api/v1/upgrade/firmware-files/{fw_id}/download?token=' in download_url
        ws.send_text(json.dumps([3, call[1], {}]))
        t.join(timeout=5)

        assert holder['resp']['state'] == 'sent'

        # Download firmware using the signed token URL (charger side)
        path_only = download_url.split('https://testserver', 1)[-1]
        dl = client.get(path_only)
        assert dl.status_code == 200 and dl.content == payload_bytes

        # Charger reports Downloading -> Installing -> Installed
        for fw_status in ('Downloading', 'Installing', 'Installed'):
            ws.send_text(json.dumps([2, f'fws-{fw_status}', 'FirmwareStatusNotification', {'status': fw_status}]))
            assert json.loads(ws.receive_text()) == [3, f'fws-{fw_status}', {}]

        jobs = client.get('/api/v1/upgrade/firmware-jobs?charger_id=CS-120-DUAL').json()
        target_job = next(j for j in jobs if j['id'] == job_id)
        assert target_job['state'] == 'completed'
        assert target_job['last_status'] == 'Installed'
        assert len(target_job['events']) == 3

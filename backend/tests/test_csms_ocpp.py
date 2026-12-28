"""Comprehensive end-to-end test suite for ChargerSetu Step 2 CSMS & OCPP 1.6J engine."""
from __future__ import annotations

import base64
import json
import threading
import time
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.database import async_database_settings
from app.main import app
from app.ocpp.manager import manager


def _basic_auth(username: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f'{username}:{password}'.encode('utf-8')).decode('ascii')
    return {'Authorization': f'Basic {token}'}


def _ws_call(ws, msg_id: str, action: str, payload: dict) -> list:
    ws.send_text(json.dumps([2, msg_id, action, payload]))
    return json.loads(ws.receive_text())


@pytest.fixture(scope='module')
def client():
    with TestClient(app, base_url='https://testserver') as c:
        yield c


@pytest.fixture(scope='module')
def admin_headers(client: TestClient) -> dict[str, str]:
    r = client.post(
        '/api/v1/auth/setup',
        json={
            'username': 'admin_test',
            'full_name': 'CSMS Admin',
            'password': 'StrongAdminPassword!123',
            'setup_code': 'test-setup-code-123456',
        },
    )
    assert r.status_code == 201, r.text
    csrf = r.json()['csrf_token']
    return {'X-CSRF-Token': csrf}


def test_postgres_url_rewriting_c6():
    url, args = async_database_settings('postgres://user:pass@db.example.com:5432/csms?sslmode=require')
    assert url.startswith('postgresql+asyncpg://user:pass@db.example.com:5432/csms')
    assert 'ssl' in args

    url2, args2 = async_database_settings('postgresql://user:pass@localhost:5432/csms?sslmode=disable')
    assert url2.startswith('postgresql+asyncpg://')
    assert args2.get('ssl') is False


def test_station_charger_tariff_rfid_crud_and_permissions(client: TestClient, admin_headers: dict[str, str]):
    # C7: Create station with NO partner_id even with SQLite PRAGMA foreign_keys=ON.
    st_a = client.post(
        '/api/v1/stations',
        headers=admin_headers,
        json={
            'name': 'Ahmedabad Highway Hub',
            'city': 'Ahmedabad',
            'state': 'Gujarat',
            'latitude': 23.0225,
            'longitude': 72.5714,
            'address': 'SG Highway',
        },
    )
    assert st_a.status_code == 201, st_a.text
    station_a_id = st_a.json()['id']

    st_b = client.post(
        '/api/v1/stations',
        headers=admin_headers,
        json={'name': 'Surat EV Plaza', 'city': 'Surat', 'state': 'Gujarat', 'latitude': 21.1702, 'longitude': 72.8311},
    )
    assert st_b.status_code == 201, st_b.text
    station_b_id = st_b.json()['id']

    # Tariff linked to chargers
    tf = client.post(
        '/api/v1/tariffs',
        headers=admin_headers,
        json={'name': 'DC Fast Standard', 'selling_price': 20.0, 'base_rate': 12.0, 'electricity_rate': 8.0, 'gst_percent': 18.0},
    )
    assert tf.status_code == 201, tf.text
    tariff_id = tf.json()['id']

    # Register two chargers: CS-DC-001 (with Basic Auth secret) and CS-AC-002 (no secret)
    c1 = client.post(
        '/api/v1/chargers',
        headers=admin_headers,
        json={
            'charger_id': 'CS-DC-001',
            'station_id': station_a_id,
            'tariff_id': tariff_id,
            'power_kw': 120,
            'power_type': 'DC',
            'connector_count': 2,
            'model': 'TurboDC-120',
            'manufacturer': 'ChargerSetu',
            'auth_secret': 'secret-dc-001',
        },
    )
    assert c1.status_code == 201, c1.text
    assert c1.json()['has_auth_secret'] is True
    assert 'auth_secret' not in c1.json()
    assert 'auth_secret_hash' not in c1.json()

    c2 = client.post(
        '/api/v1/chargers',
        headers=admin_headers,
        json={
            'charger_id': 'CS-AC-002',
            'station_id': station_b_id,
            'power_kw': 22,
            'power_type': 'AC',
            'connector_count': 2,
            'model': 'WallAC-22',
            'manufacturer': 'ChargerSetu',
        },
    )
    assert c2.status_code == 201, c2.text

    # Register a disabled charger to test auth_enabled=False rejection
    c3 = client.post(
        '/api/v1/chargers',
        headers=admin_headers,
        json={'charger_id': 'CS-DISABLED', 'station_id': station_a_id, 'power_kw': 7.4, 'auth_enabled': False},
    )
    assert c3.status_code == 201

    # Register RFID users (active, blocked, expired)
    rfid_ok = client.post(
        '/api/v1/rfid',
        headers=admin_headers,
        json={'name': 'Aarav Driver', 'tag': 'TAG-OK-01', 'customer_ref': 'CUST-101', 'phone': '9000000001'},
    )
    assert rfid_ok.status_code == 201, rfid_ok.text
    rfid_ok_id = rfid_ok.json()['id']

    rfid_blk = client.post(
        '/api/v1/rfid',
        headers=admin_headers,
        json={'name': 'Blocked Driver', 'tag': 'TAG-BLK-01', 'customer_ref': 'CUST-102'},
    )
    assert rfid_blk.status_code == 201
    blk_res = client.post(f"/api/v1/rfid/{rfid_blk.json()['id']}/block", headers=admin_headers, json={'reason': 'Lost card'})
    assert blk_res.status_code == 200 and blk_res.json()['status'] == 'Blocked'

    rfid_exp = client.post(
        '/api/v1/rfid',
        headers=admin_headers,
        json={'name': 'Expired Driver', 'tag': 'TAG-EXP-01', 'expiry_date': '2020-01-01'},
    )
    assert rfid_exp.status_code == 201

    # Test PATCH /auth/me works (fixes 405 from Step 1 audit)
    me_patch = client.patch('/api/v1/auth/me', headers=admin_headers, json={'username': 'admin_test'})
    assert me_patch.status_code == 200
    assert 'analytics.read' in me_patch.json()['permissions']

    # Test C3: employee with limited permissions is blocked from admin/OCPP endpoints
    emp = client.post(
        '/api/v1/auth/users',
        headers=admin_headers,
        json={
            'username': 'viewer_emp',
            'full_name': 'Read Only Viewer',
            'password': 'ViewerPassword!123',
            'permissions': ['analytics.read'],
        },
    )
    assert emp.status_code == 201, emp.text
    assert emp.json()['permissions'] == ['analytics.read']

    # Offline remote command returns NotConnected (NEVER fake success!)
    offline_cmd = client.post(
        '/api/v1/ocpp/execute',
        headers=admin_headers,
        json={'charger_id': 'CS-DC-001', 'action': 'Reset', 'payload': {'type': 'Soft'}},
    )
    assert offline_cmd.status_code == 200
    assert offline_cmd.json()['status'] == 'NotConnected'
    assert offline_cmd.json()['confirmed'] is False

    # Verify restricted employee session gets 403 on OCPP execute (swap cookies without nested lifespan)
    saved_cookies = dict(client.cookies)
    client.cookies.clear()
    login = client.post('/api/v1/auth/login', json={'username': 'viewer_emp', 'password': 'ViewerPassword!123'})
    assert login.status_code == 200
    emp_hdrs = {'X-CSRF-Token': login.json()['csrf_token']}
    assert client.get('/api/v1/analytics/summary').status_code == 200
    denied = client.post(
        '/api/v1/ocpp/execute',
        headers=emp_hdrs,
        json={'charger_id': 'CS-DC-001', 'action': 'Reset', 'payload': {'type': 'Hard'}},
    )
    assert denied.status_code == 403
    client.cookies.clear()
    for k, v in saved_cookies.items():
        client.cookies.set(k, v)

    # Verify RFID authorize endpoint
    assert client.post('/api/v1/rfid/authorize', headers=admin_headers, json={'id_tag': 'TAG-OK-01'}).json()['idTagInfo']['status'] == 'Accepted'
    assert client.post('/api/v1/rfid/authorize', headers=admin_headers, json={'id_tag': 'TAG-BLK-01'}).json()['idTagInfo']['status'] == 'Blocked'
    assert client.post('/api/v1/rfid/authorize', headers=admin_headers, json={'id_tag': 'TAG-EXP-01'}).json()['idTagInfo']['status'] == 'Expired'
    assert client.post('/api/v1/rfid/authorize', headers=admin_headers, json={'id_tag': 'TAG-UNKNOWN'}).json()['idTagInfo']['status'] == 'Invalid'

    # Keep ID handy on module for subsequent test
    test_station_charger_tariff_rfid_crud_and_permissions.rfid_ok_id = rfid_ok_id


def test_websocket_auth_rejection_c2(client: TestClient):
    # Unknown charger rejected
    with pytest.raises(Exception):
        with client.websocket_connect('/ws/ocpp/UNKNOWN-CP', subprotocols=['ocpp1.6']) as ws:
            ws.receive_text()

    # Disabled charger rejected
    with pytest.raises(Exception):
        with client.websocket_connect('/ws/ocpp/CS-DISABLED', subprotocols=['ocpp1.6']) as ws:
            ws.receive_text()

    # Secret-protected charger rejected without auth header
    with pytest.raises(Exception):
        with client.websocket_connect('/ws/ocpp/CS-DC-001', subprotocols=['ocpp1.6']) as ws:
            ws.receive_text()

    # Secret-protected charger rejected with wrong password
    with pytest.raises(Exception):
        with client.websocket_connect('/ws/ocpp/CS-DC-001', subprotocols=['ocpp1.6'], headers=_basic_auth('CS-DC-001', 'wrong-pass')) as ws:
            ws.receive_text()


def test_full_ocpp_lifecycle_multi_charger_and_faults(client: TestClient, admin_headers: dict[str, str]):
    with (
        client.websocket_connect('/ws/ocpp/CS-DC-001', subprotocols=['ocpp1.6'], headers=_basic_auth('CS-DC-001', 'secret-dc-001')) as ws1,
        client.websocket_connect('/ws/ocpp/CS-AC-002', subprotocols=['ocpp1.6']) as ws2,
    ):
        assert ws1.accepted_subprotocol == 'ocpp1.6'
        assert ws2.accepted_subprotocol == 'ocpp1.6'

        # BootNotification on both chargers
        boot1 = _ws_call(ws1, 'boot-1', 'BootNotification', {
            'chargePointVendor': 'ABB-Test',
            'chargePointModel': 'Terra-120',
            'chargePointSerialNumber': 'SN-DC-1001',
            'firmwareVersion': '2.4.1',
        })
        assert boot1[0] == 3 and boot1[1] == 'boot-1' and boot1[2]['status'] == 'Accepted'

        boot2 = _ws_call(ws2, 'boot-2', 'BootNotification', {
            'chargePointVendor': 'Delta-Test',
            'chargePointModel': 'AC-MAX-22',
            'firmwareVersion': '1.9.0',
        })
        assert boot2[0] == 3 and boot2[2]['status'] == 'Accepted'

        # Heartbeat
        hb1 = _ws_call(ws1, 'hb-1', 'Heartbeat', {})
        assert hb1[0] == 3 and 'currentTime' in hb1[2]

        # DataTransfer
        dt1 = _ws_call(ws1, 'dt-1', 'DataTransfer', {'vendorId': 'ChargerSetu', 'messageId': 'diag', 'data': 'ok'})
        assert dt1[0] == 3 and dt1[2]['status'] == 'Accepted'

        # Invalid JSON -> FormationViolation CALLERROR
        ws1.send_text('{not-json')
        err_json = json.loads(ws1.receive_text())
        assert err_json[0] == 4 and err_json[2] == 'FormationViolation'

        # Unknown action -> NotImplemented CALLERROR
        unknown = _ws_call(ws1, 'unk-1', 'NonExistentAction', {})
        assert unknown[0] == 4 and unknown[1] == 'unk-1' and unknown[2] == 'NotImplemented'

        # StatusNotification: Available on Conn 1, Faulted on Conn 2
        st1 = _ws_call(ws1, 'st-1', 'StatusNotification', {'connectorId': 1, 'errorCode': 'NoError', 'status': 'Available'})
        assert st1 == [3, 'st-1', {}]
        st_fault = _ws_call(ws1, 'st-2', 'StatusNotification', {
            'connectorId': 2,
            'errorCode': 'OverVoltage',
            'vendorErrorCode': 'E402',
            'info': 'DC bus over-voltage',
            'status': 'Faulted',
        })
        assert st_fault == [3, 'st-2', {}]

        # Verify fault appears in monitoring overview
        mon = client.get('/api/v1/monitoring/overview').json()
        assert mon['open_faults_count'] == 1
        assert mon['open_faults'][0]['error_code'] == 'OverVoltage'
        assert mon['online_chargers'] == 2

        # Resolve fault via StatusNotification back to Available
        _ws_call(ws1, 'st-3', 'StatusNotification', {'connectorId': 2, 'errorCode': 'NoError', 'status': 'Available'})
        mon2 = client.get('/api/v1/monitoring/overview').json()
        assert mon2['open_faults_count'] == 0

        # Authorize valid vs blocked tag
        auth_ok = _ws_call(ws1, 'auth-1', 'Authorize', {'idTag': 'TAG-OK-01'})
        assert auth_ok[2]['idTagInfo']['status'] == 'Accepted'
        auth_blk = _ws_call(ws1, 'auth-2', 'Authorize', {'idTag': 'TAG-BLK-01'})
        assert auth_blk[2]['idTagInfo']['status'] == 'Blocked'

        # StartTransaction blocked tag rejected
        start_blk = _ws_call(ws1, 'start-blk', 'StartTransaction', {
            'connectorId': 1, 'idTag': 'TAG-BLK-01', 'meterStart': 5000, 'timestamp': '2026-12-25T10:00:00Z',
        })
        assert start_blk[2]['transactionId'] == 0 and start_blk[2]['idTagInfo']['status'] == 'Blocked'

        # StartTransaction valid tag creates Charging session with integer transactionId
        start_ok = _ws_call(ws1, 'start-1', 'StartTransaction', {
            'connectorId': 1, 'idTag': 'TAG-OK-01', 'meterStart': 10000, 'timestamp': '2026-12-25T10:00:00Z',
        })
        tx_id = start_ok[2]['transactionId']
        assert isinstance(tx_id, int) and tx_id > 0
        assert start_ok[2]['idTagInfo']['status'] == 'Accepted'

        # Send MeterValues with Voltage, Current, Power, Energy, SoC
        mv = _ws_call(ws1, 'mv-1', 'MeterValues', {
            'connectorId': 1,
            'transactionId': tx_id,
            'meterValue': [{
                'timestamp': '2026-12-25T10:15:00Z',
                'sampledValue': [
                    {'value': '400.5', 'measurand': 'Voltage', 'unit': 'V'},
                    {'value': '125.0', 'measurand': 'Current.Import', 'unit': 'A'},
                    {'value': '50000', 'measurand': 'Power.Active.Import', 'unit': 'W'},
                    {'value': '16250', 'measurand': 'Energy.Active.Import.Register', 'unit': 'Wh'},
                    {'value': '55', 'measurand': 'SoC', 'unit': 'Percent'},
                ],
            }],
        })
        assert mv == [3, 'mv-1', {}]

        # Check live session & telemetry persisted
        detail = client.get('/api/v1/chargers/CS-DC-001').json()
        assert detail['charger']['manufacturer'] == 'ABB-Test'
        assert detail['charger']['model'] == 'Terra-120'
        assert detail['charger']['firmware_version'] == '2.4.1'
        assert detail['charger']['latest_voltage_v'] == 400.5
        assert detail['charger']['latest_current_a'] == 125.0
        assert detail['charger']['latest_power_kw'] == 50.0
        assert detail['charger']['latest_soc_percent'] == 55.0
        assert len(detail['telemetry']) == 1

        # StopTransaction: MUST NOT include transactionId in CALLRESULT (OCPP 1.6J spec)
        stop = _ws_call(ws1, 'stop-1', 'StopTransaction', {
            'transactionId': tx_id,
            'idTag': 'TAG-OK-01',
            'meterStop': 22500,
            'timestamp': '2026-12-25T10:30:00Z',
            'reason': 'Local',
        })
        assert stop[0] == 3 and 'transactionId' not in stop[2]
        assert stop[2]['idTagInfo']['status'] == 'Accepted'

        # Verify final energy = (22500-10000)/1000 = 12.5 kWh, amount = 12.5 * 20 = 250.0, duration = 1800s
        sessions = client.get('/api/v1/sessions?charger_id=CS-DC-001').json()
        assert len(sessions) == 1
        s = sessions[0]
        assert s['status'] == 'Completed'
        assert s['energy_kwh'] == 12.5
        assert s['amount_inr'] == 250.0
        assert s['duration_seconds'] == 1800

        # Verify RFID transaction mapping
        rfid_tx = client.get(f'/api/v1/rfid/{test_station_charger_tariff_rfid_crud_and_permissions.rfid_ok_id}/transactions').json()
        assert len(rfid_tx) == 1 and rfid_tx[0]['ocpp_transaction_id'] == tx_id


def test_all_remote_commands_and_correlation_check(client: TestClient, admin_headers: dict[str, str]):
    def _run_command(path: str, body: dict, holder: dict):
        holder['resp'] = client.post(path, headers=admin_headers, json=body).json()

    with (
        client.websocket_connect('/ws/ocpp/CS-DC-001', subprotocols=['ocpp1.6'], headers=_basic_auth('CS-DC-001', 'secret-dc-001')) as ws1,
        client.websocket_connect('/ws/ocpp/CS-AC-002', subprotocols=['ocpp1.6']) as ws2,
    ):
        def dispatch_and_respond(endpoint: str, body: dict, cp_reply_fn, ws=ws1):
            holder: dict = {}
            t = threading.Thread(target=_run_command, args=(endpoint, body, holder))
            t.start()
            call_frame = json.loads(ws.receive_text())
            assert call_frame[0] == 2
            reply = cp_reply_fn(call_frame)
            ws.send_text(json.dumps(reply))
            t.join(timeout=5)
            return call_frame, holder['resp']

        # 1. RemoteStartTransaction — stays 'Starting' (NOT 'Charging') until charger sends StartTransaction!
        _, rs = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/remote-start',
            {'id_tag': 'TAG-OK-01', 'connector_id': 1},
            lambda f: [3, f[1], {'status': 'Accepted'}],
        )
        assert rs['status'] == 'Accepted' and rs['confirmed'] is True
        rs_session = client.get(f"/api/v1/sessions/{rs['session_id']}").json()['session']
        assert rs_session['status'] == 'Starting'

        # 2. RemoteStopTransaction
        _, rstop = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/remote-stop',
            {'transaction_id': 999},
            lambda f: [3, f[1], {'status': 'Rejected'}],
        )
        assert rstop['status'] == 'Rejected' and rstop['confirmed'] is True

        # 3. Reset
        _, rst = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/reset',
            {'type': 'Soft'},
            lambda f: [3, f[1], {'status': 'Accepted'}],
        )
        assert rst['status'] == 'Accepted' and rst['confirmed'] is True

        # 4. UnlockConnector
        _, unl = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/unlock-connector',
            {'connector_id': 1},
            lambda f: [3, f[1], {'status': 'Unlocked'}],
        )
        assert unl['status'] == 'Unlocked' and unl['confirmed'] is True

        # 5. ChangeAvailability (persists to connector)
        _, cav = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/change-availability',
            {'connector_id': 2, 'type': 'Inoperative'},
            lambda f: [3, f[1], {'status': 'Accepted'}],
        )
        assert cav['status'] == 'Accepted'
        conns = client.get('/api/v1/chargers/CS-DC-001/connectors').json()
        assert next(c for c in conns if c['connector_no'] == 2)['availability'] == 'Inoperative'

        # 6. GetConfiguration (persists reported config keys)
        _, gcfg = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/get-configuration',
            {'keys': ['HeartbeatInterval']},
            lambda f: [3, f[1], {'configurationKey': [{'key': 'HeartbeatInterval', 'readonly': False, 'value': '60'}], 'unknownKey': []}],
        )
        assert gcfg['confirmed'] is True
        detail = client.get('/api/v1/chargers/CS-DC-001').json()
        assert detail['charger']['configuration']['HeartbeatInterval']['value'] == '60'

        # 7. ChangeConfiguration (updates stored config key)
        _, ccfg = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/change-configuration',
            {'key': 'HeartbeatInterval', 'value': '30'},
            lambda f: [3, f[1], {'status': 'Accepted'}],
        )
        assert ccfg['status'] == 'Accepted'
        detail2 = client.get('/api/v1/chargers/CS-DC-001').json()
        assert detail2['charger']['configuration']['HeartbeatInterval']['value'] == '30'

        # 8. TriggerMessage
        _, trig = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/trigger-message',
            {'requested_message': 'MeterValues', 'connector_id': 1},
            lambda f: [3, f[1], {'status': 'Accepted'}],
        )
        assert trig['status'] == 'Accepted'

        # CALLERROR handling from charger
        _, cerr = dispatch_and_respond(
            '/api/v1/ocpp/chargers/CS-DC-001/unlock-connector',
            {'connector_id': 1},
            lambda f: [4, f[1], 'InternalError', 'Lock jammed', {}],
        )
        assert cerr['status'] == 'CallError' and cerr['confirmed'] is False and cerr['error_code'] == 'InternalError'

        # Correlation mismatch: ws2 tries to answer ws1's command -> ignored/logged as SecurityError
        holder: dict = {}
        t = threading.Thread(target=_run_command, args=('/api/v1/ocpp/chargers/CS-DC-001/reset', {'type': 'Soft'}, holder))
        t.start()
        call_frame = json.loads(ws1.receive_text())
        ws2.send_text(json.dumps([3, call_frame[1], {'status': 'Accepted'}]))
        time.sleep(0.1)
        ws1.send_text(json.dumps([3, call_frame[1], {'status': 'Rejected'}]))
        t.join(timeout=5)
        assert holder['resp']['status'] == 'Rejected'  # trusted ws1, NOT spoofed ws2!


def test_disconnect_interrupted_session_and_recovery(client: TestClient, admin_headers: dict[str, str]):
    with client.websocket_connect('/ws/ocpp/CS-AC-002', subprotocols=['ocpp1.6']) as ws:
        start = _ws_call(ws, 'ac-start-1', 'StartTransaction', {
            'connectorId': 1, 'idTag': 'TAG-OK-01', 'meterStart': 1000, 'timestamp': '2026-12-25T11:00:00Z',
        })
        tx_int = start[2]['transactionId']
        assert tx_int > 0
        _ws_call(ws, 'ac-mv-1', 'MeterValues', {
            'connectorId': 1,
            'transactionId': tx_int,
            'meterValue': [{'timestamp': '2026-12-25T11:10:00Z', 'sampledValue': [
                {'value': '3500', 'measurand': 'Energy.Active.Import.Register', 'unit': 'Wh'},
            ]}],
        })

    # Wait briefly for async disconnect teardown to commit in TestClient worker thread
    ch = None
    for _ in range(20):
        ch = client.get('/api/v1/chargers/CS-AC-002').json()
        if not ch['charger']['is_online']:
            break
        time.sleep(0.05)
    assert ch is not None and ch['charger']['is_online'] is False
    assert ch['charger']['status'] == 'Offline'
    assert any(c['event_type'] == 'connected' and c['disconnected_at'] for c in ch['connections'])

    interrupted = client.get('/api/v1/sessions?charger_id=CS-AC-002&interrupted=true').json()
    assert len(interrupted) == 1
    assert interrupted[0]['status'] == 'Interrupted'
    sid = interrupted[0]['transaction_id']

    # Operator recovers interrupted session
    rec = client.post(f'/api/v1/sessions/{sid}/recover', headers=admin_headers, json={'meter_stop_wh': 4000, 'reason': 'PowerLossRecovered'})
    assert rec.status_code == 200
    assert rec.json()['session']['status'] == 'Completed'
    assert rec.json()['session']['energy_kwh'] == 3.0
    assert rec.json()['session']['interrupted'] is False

    # Verify persistent OCPP logs and commands populated
    logs = client.get('/api/v1/ocpp/logs?limit=500').json()
    assert len(logs) >= 15
    cmds = client.get('/api/v1/ocpp/commands?limit=50').json()
    assert len(cmds) >= 8

    # Verify real analytics summary reflects actual DB records
    summary = client.get('/api/v1/analytics/summary').json()
    assert summary['stations'] == 2
    assert summary['chargers'] == 3
    assert summary['energy'] >= 15.5


def test_reconnection_supersedes_old_socket_without_dropping_new(client: TestClient):
    with client.websocket_connect('/ws/ocpp/CS-AC-002', subprotocols=['ocpp1.6']) as ws_old:
        hb_old = _ws_call(ws_old, 'hb-old', 'Heartbeat', {})
        assert hb_old[0] == 3
        with client.websocket_connect('/ws/ocpp/CS-AC-002', subprotocols=['ocpp1.6']) as ws_new:
            hb_new = _ws_call(ws_new, 'hb-new', 'Heartbeat', {})
            assert hb_new[0] == 3
            # While ws_new is connected, charger must remain online even after ws_old closes
            ch_mid = client.get('/api/v1/chargers/CS-AC-002').json()
            assert ch_mid['charger']['is_online'] is True
            assert ch_mid['charger']['live_connected'] is True

    # Confirm connection history records reconnected/superseded events
    ch_end = client.get('/api/v1/chargers/CS-AC-002').json()
    event_types = {c['event_type'] for c in ch_end['connections']}
    assert 'reconnected' in event_types or 'superseded' in event_types


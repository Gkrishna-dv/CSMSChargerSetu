"""Step 5 Complete System Validation, Multi-Charger Simulator, Security & Reliability Tests."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.ocpp.manager import manager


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
            json={'username': 'admin_step5', 'full_name': 'Step 5 Admin', 'password': 'StrongAdminPassword!123', 'setup_code': 'test-setup-code-123456'},
        )
        assert r.status_code == 201
        return {'X-CSRF-Token': r.json()['csrf_token']}
    for uname in ('admin_test', 'admin_step3', 'admin_step4', 'admin_wa', 'admin_bill', 'admin_ep', 'admin_mob', 'admin_step5'):
        r = client.post('/api/v1/auth/login', json={'username': uname, 'password': 'StrongAdminPassword!123'})
        if r.status_code == 200:
            return {'X-CSRF-Token': r.json()['csrf_token']}
    raise AssertionError('Auth failed')


def test_security_headers_csrf_rbac_and_input_limits(client: TestClient, admin_headers: dict[str, str]):
    # 1. Readiness, Metrics & Security headers
    ready = client.get('/health/ready')
    assert ready.status_code == 200
    assert ready.json()['database'] == 'ok'
    assert ready.json()['payment_gateway_mode'] == 'sandbox'
    assert ready.headers.get('X-Content-Type-Options') == 'nosniff'
    assert ready.headers.get('X-Frame-Options') == 'DENY'
    assert 'X-Response-Time-Ms' in ready.headers

    metrics = client.get('/metrics')
    assert metrics.status_code == 200
    assert metrics.json()['watchdog_running'] is True

    # 2. Default settings have no hardcoded personal phone numbers
    s = client.get('/api/v1/settings').json()
    assert '9904940009' not in (s.get('recipients') or [])

    # 3. CSRF enforcement: mutating request without X-CSRF-Token MUST be rejected (403)
    no_csrf = client.post('/api/v1/stations', json={'name': 'CSRF Blocked Site', 'city': 'Test'})
    assert no_csrf.status_code == 403

    # 4. RBAC & EV auto-approval prevention for non-admin employee
    emp = client.post(
        '/api/v1/auth/users',
        headers=admin_headers,
        json={
            'username': 'tech_step5',
            'full_name': 'Tech Employee',
            'password': 'TechPassword!1234',
            'permissions': ['chargers.manage', 'analytics.read'],
        },
    )
    assert emp.status_code in (201, 409)

    saved_cookies = dict(client.cookies)
    client.cookies.clear()
    login = client.post('/api/v1/auth/login', json={'username': 'tech_step5', 'password': 'TechPassword!1234'})
    assert login.status_code == 200
    emp_hdrs = {'X-CSRF-Token': login.json()['csrf_token']}

    # Employee without settings.manage / tickets.manage gets 403
    assert client.get('/api/v1/settings').status_code == 403
    assert client.get('/api/v1/tickets').status_code == 403

    # Employee submitting EV variant with is_authorized=True MUST stay 'pending' (only admin can pre-approve)
    ev_sub = client.post(
        '/api/v1/upgrade/ev-compatibility',
        headers=emp_hdrs,
        json={'manufacturer': 'Hyundai', 'model': 'Ioniq 5', 'variant': 'RWD', 'battery_variant': '72.6 kWh', 'is_authorized': True},
    )
    assert ev_sub.status_code == 201
    assert ev_sub.json()['source_status'] == 'pending'

    # Restore admin cookies
    client.cookies.clear()
    for k, v in saved_cookies.items():
        client.cookies.set(k, v)

    # 5. Oversized complaint attachment (> 5 MiB) rejected with 413
    st = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'Sec Hub', 'city': 'Gandhinagar'}).json()
    client.post('/api/v1/chargers', headers=admin_headers, json={'charger_id': 'CS-SEC-01', 'station_id': st['id'], 'power_kw': 30})
    huge = b'x' * (5 * 1024 * 1024 + 1024)
    att = client.post(
        '/api/v1/public/complaints',
        data={
            'charger_id': 'CS-SEC-01',
            'customer_name': 'Test User',
            'customer_phone': '9000012345',
            'customer_email': 'test@example.com',
            'issue_category': 'Other',
            'issue_description': 'Oversized file test',
        },
        files={'attachment': ('huge.bin', huge, 'application/octet-stream')},
    )
    assert att.status_code == 413


def test_rate_limiting_middleware(client: TestClient):
    old_limit = settings.rate_limit_per_minute
    settings.rate_limit_per_minute = 3
    try:
        statuses = []
        for _ in range(5):
            r = client.post('/api/v1/mobile/auth/login', json={'mobile': '+910000000000', 'password': 'wrongpassword123'})
            statuses.append(r.status_code)
        assert 429 in statuses
    finally:
        settings.rate_limit_per_minute = old_limit


def test_multi_station_concurrent_chargers_and_heartbeat_watchdog(client: TestClient, admin_headers: dict[str, str]):
    # Create 2 stations and 4 chargers (8 connectors) for concurrent OCPP 1.6J simulation
    s1 = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'Sim Station North', 'city': 'Ahmedabad', 'latitude': 23.1, 'longitude': 72.6}).json()
    s2 = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'Sim Station South', 'city': 'Surat', 'latitude': 21.2, 'longitude': 72.8}).json()

    charger_ids = ['SIM-N-01', 'SIM-N-02', 'SIM-S-01', 'SIM-S-02']
    for idx, cid in enumerate(charger_ids):
        sid = s1['id'] if idx < 2 else s2['id']
        r = client.post(
            '/api/v1/chargers',
            headers=admin_headers,
            json={'charger_id': cid, 'station_id': sid, 'power_kw': 120, 'connector_count': 2},
        )
        assert r.status_code == 201, r.text

    client.post('/api/v1/rfid', headers=admin_headers, json={'name': 'Fleet Sim Driver', 'tag': 'SIM-FLEET-01'})

    t0 = time.monotonic()
    with (
        client.websocket_connect('/ws/ocpp/SIM-N-01', subprotocols=['ocpp1.6']) as ws1,
        client.websocket_connect('/ws/ocpp/SIM-N-02', subprotocols=['ocpp1.6']) as ws2,
        client.websocket_connect('/ws/ocpp/SIM-S-01', subprotocols=['ocpp1.6']) as ws3,
        client.websocket_connect('/ws/ocpp/SIM-S-02', subprotocols=['ocpp1.6']) as ws4,
    ):
        sockets = [ws1, ws2, ws3, ws4]
        now_iso = datetime.now(timezone.utc).isoformat()

        # Concurrent BootNotification + Heartbeat + StatusNotification across all 4 chargers
        tx_ids = []
        for i, ws in enumerate(sockets):
            ws.send_text(json.dumps([2, f'b-{i}', 'BootNotification', {'chargePointVendor': 'SimOEM', 'chargePointModel': 'Sim120', 'firmwareVersion': '1.0.5'}]))
            assert json.loads(ws.receive_text())[2]['status'] == 'Accepted'

            ws.send_text(json.dumps([2, f'h-{i}', 'Heartbeat', {}]))
            assert 'currentTime' in json.loads(ws.receive_text())[2]

            ws.send_text(json.dumps([2, f'st-{i}', 'StatusNotification', {'connectorId': 1, 'errorCode': 'NoError', 'status': 'Available'}]))
            assert json.loads(ws.receive_text())[0] == 3

            # Concurrent charging sessions on connector 1 of all 4 chargers
            ws.send_text(json.dumps([2, f'tx-{i}', 'StartTransaction', {'connectorId': 1, 'idTag': 'SIM-FLEET-01', 'meterStart': 1000, 'timestamp': now_iso}]))
            tx_resp = json.loads(ws.receive_text())
            assert tx_resp[2]['idTagInfo']['status'] == 'Accepted'
            tx_ids.append(tx_resp[2]['transactionId'])

            # Stream MeterValues
            ws.send_text(json.dumps([2, f'mv-{i}', 'MeterValues', {
                'connectorId': 1,
                'transactionId': tx_ids[-1],
                'meterValue': [{'timestamp': now_iso, 'sampledValue': [
                    {'value': '400', 'measurand': 'Voltage', 'unit': 'V'},
                    {'value': '100', 'measurand': 'Current.Import', 'unit': 'A'},
                    {'value': '40000', 'measurand': 'Power.Active.Import', 'unit': 'W'},
                    {'value': '6000', 'measurand': 'Energy.Active.Import.Register', 'unit': 'Wh'},
                ]}],
            }]))
            assert json.loads(ws.receive_text())[0] == 3

        assert len(set(tx_ids)) == 4

        # Verify /health/ready reports 4 connected chargers & >= 4 active sessions
        ready = client.get('/health/ready').json()
        assert ready['ocpp_connected_chargers'] >= 4
        assert ready['active_sessions'] >= 4

        # Stop all 4 cleanly
        for i, ws in enumerate(sockets):
            ws.send_text(json.dumps([2, f'stop-{i}', 'StopTransaction', {'transactionId': tx_ids[i], 'idTag': 'SIM-FLEET-01', 'meterStop': 6000, 'timestamp': now_iso, 'reason': 'Local'}]))
            stop_resp = json.loads(ws.receive_text())
            assert stop_resp[0] == 3 and 'transactionId' not in stop_resp[2]

    elapsed = round(time.monotonic() - t0, 2)
    assert elapsed < 10.0

    # Verify new /api/v1/analytics/report endpoint computes real DB metrics cleanly
    rep = client.get('/api/v1/analytics/report?period=30d&granularity=day')
    assert rep.status_code == 200, rep.text
    rep_body = rep.json()
    assert rep_body['kpis']['sessions'] >= 4
    assert rep_body['kpis']['energy_kwh'] >= 20.0
    assert isinstance(rep_body['by_source'], list) and len(rep_body['by_source']) >= 1
    assert isinstance(rep_body['stations'], list) and len(rep_body['stations']) >= 2
    assert rep_body['session_outcomes']['completed'] >= 4
    assert rep_body['energy_matching']['in_recorded_sessions_kwh'] >= 20.0

    # Verify Maintenance Tickets + Service Requests CRUD & PATCH workflow
    t_create = client.post('/api/v1/tickets', headers=admin_headers, json={'title': 'Fault: UnderVoltage on SIM-N-01', 'charger': 'SIM-N-01', 'priority': 'High'})
    assert t_create.status_code == 201, t_create.text
    tid = t_create.json()['id']
    assert t_create.json()['is_service_request'] is False
    t_patch = client.patch(f'/api/v1/tickets/{tid}', headers=admin_headers, json={'status': 'Resolved', 'assignee': 'Ops Tech'})
    assert t_patch.status_code == 200 and t_patch.json()['status'] == 'Resolved' and t_patch.json()['assignee'] == 'Ops Tech'
    sr_create = client.post('/api/v1/tickets', headers=admin_headers, json={'customer_name': 'Ankit', 'issue_category': 'Refund', 'description': 'Balance refund check'})
    assert sr_create.status_code == 201 and sr_create.json()['is_service_request'] is True

    # Verify heartbeat timeout watchdog unit behavior cleanly on the app's event loop
    with client.websocket_connect('/ws/ocpp/SIM-N-01', subprotocols=['ocpp1.6']) as _ws_stale:
        # Backdate last_communication on in-memory connection and trigger watchdog check
        conn = manager.chargers.get('SIM-N-01')
        assert conn is not None
        conn.last_communication = '2020-01-01T00:00:00Z'
        assert client.portal is not None
        timed_out = client.portal.call(manager.check_stale_heartbeats, 10)
        assert 'SIM-N-01' in timed_out
        assert 'SIM-N-01' not in manager.chargers

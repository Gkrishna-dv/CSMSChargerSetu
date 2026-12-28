"""Step 4 Module G tests: Customer Mobile API (auth, nearby stations, QR scan, wallet, sessions)."""
from __future__ import annotations

import json
import threading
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
            json={'username': 'admin_mob', 'full_name': 'Mob Admin', 'password': 'StrongAdminPassword!123', 'setup_code': 'test-setup-code-123456'},
        )
        assert r.status_code == 201
        return {'X-CSRF-Token': r.json()['csrf_token']}
    for uname in ('admin_test', 'admin_step3', 'admin_step4', 'admin_wa', 'admin_bill', 'admin_ep', 'admin_mob'):
        r = client.post('/api/v1/auth/login', json={'username': uname, 'password': 'StrongAdminPassword!123'})
        if r.status_code == 200:
            return {'X-CSRF-Token': r.json()['csrf_token']}
    raise AssertionError('Auth failed')


def test_mobile_customer_flow(client: TestClient, admin_headers: dict[str, str]):
    st = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'Mobile Hub', 'city': 'Ahmedabad', 'latitude': 23.0225, 'longitude': 72.5714}).json()
    client.post('/api/v1/chargers', headers=admin_headers, json={'charger_id': 'CS-MOB-01', 'station_id': st['id'], 'power_kw': 60, 'connector_count': 2})

    # Register & login customer
    reg = client.post(
        '/api/v1/mobile/auth/register',
        json={'full_name': 'Dev Driver', 'mobile': '+919900112233', 'password': 'DriverPass!123', 'email': 'dev@example.com', 'vehicle_make': 'MG', 'vehicle_model': 'ZS EV'},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()['access_token']
    mob_hdrs = {'Authorization': f'Bearer {token}'}

    # Profile & nearby stations (Haversine distance)
    prof = client.get('/api/v1/mobile/profile', headers=mob_hdrs)
    assert prof.status_code == 200 and prof.json()['vehicle_model'] == 'ZS EV'

    nearby = client.get('/api/v1/mobile/stations/nearby?lat=23.02&lng=72.57&radius_km=50')
    assert nearby.status_code == 200 and any(s['name'] == 'Mobile Hub' for s in nearby.json())

    # QR scan charger lookup
    scan = client.get('/api/v1/mobile/chargers/CS-MOB-01')
    assert scan.status_code == 200 and len(scan.json()['connectors']) == 2

    # Credit customer wallet, then start & stop session via mobile API + live OCPP socket
    wallet_info = client.get('/api/v1/mobile/wallet', headers=mob_hdrs).json()
    assert client.post(f"/api/v1/wallets/{wallet_info['wallet_id']}/credit", headers=admin_headers, json={'amount': 300, 'reference': 'MOB-TOPUP'}).status_code == 200

    with client.websocket_connect('/ws/ocpp/CS-MOB-01', subprotocols=['ocpp1.6']) as ws:
        holder: dict = {}
        def _start():
            holder['resp'] = client.post(
                '/api/v1/mobile/sessions/start',
                headers=mob_hdrs,
                json={'charger_id': 'CS-MOB-01', 'connector_no': 1, 'billing_mode': 'amount', 'value': 100, 'payment_method': 'Wallet'},
            )
        t = threading.Thread(target=_start)
        t.start()
        call = json.loads(ws.receive_text())
        assert call[0] == 2 and call[2] == 'RemoteStartTransaction'
        ws.send_text(json.dumps([3, call[1], {'status': 'Accepted'}]))
        t.join(timeout=5)
        assert holder['resp'].status_code == 201
        sid = holder['resp'].json()['session_id']

    hist = client.get('/api/v1/mobile/sessions', headers=mob_hdrs).json()
    assert any(s['transaction_id'] == sid for s in hist['sessions'])

    # Logout revokes bearer token
    assert client.post('/api/v1/mobile/auth/logout', headers=mob_hdrs).status_code == 204
    assert client.get('/api/v1/mobile/profile', headers=mob_hdrs).status_code == 401

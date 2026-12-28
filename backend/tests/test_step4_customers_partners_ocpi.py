"""Step 4 Modules E & F tests: Customers, Partners/Settlements, and OCPI 2.2.1 Roaming."""
from __future__ import annotations

import json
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
            json={'username': 'admin_ep', 'full_name': 'EP Admin', 'password': 'StrongAdminPassword!123', 'setup_code': 'test-setup-code-123456'},
        )
        assert r.status_code == 201
        return {'X-CSRF-Token': r.json()['csrf_token']}
    for uname in ('admin_test', 'admin_step3', 'admin_step4', 'admin_wa', 'admin_bill', 'admin_ep'):
        r = client.post('/api/v1/auth/login', json={'username': uname, 'password': 'StrongAdminPassword!123'})
        if r.status_code == 200:
            return {'X-CSRF-Token': r.json()['csrf_token']}
    raise AssertionError('Auth failed')


def test_customers_partners_settlements_and_ocpi(client: TestClient, admin_headers: dict[str, str]):
    # ── Module E: Customer & Partner Management ───────────────────────────────
    cust = client.post(
        '/api/v1/customers',
        headers=admin_headers,
        json={'full_name': 'Riya Patel', 'mobile': '+919825011223', 'email': 'riya@example.com', 'vehicle_make': 'Tata', 'vehicle_model': 'Nexon EV'},
    )
    assert cust.status_code == 201, cust.text
    cid = cust.json()['id']

    rfid = client.post(f'/api/v1/customers/{cid}/rfid', headers=admin_headers, json={'tag': 'RIYA-RFID-01'})
    assert rfid.status_code == 201 and rfid.json()['customer_id'] == cid

    # Partner CPO registration (no plaintext password in response)
    partner = client.post(
        '/api/v1/partners',
        headers=admin_headers,
        json={'organisation_name': 'SolarCharge CPO', 'email': 'cpo@solarcharge.example', 'mobile': '9825000001', 'revenue_share': 70.0},
    )
    assert partner.status_code == 201, partner.text
    pid = partner.json()['id']
    assert 'temporary_password' not in partner.json()
    assert 'password' not in partner.json()
    assert partner.json()['verification_status'] == 'Pending'

    # Station ownership assignment + charger + tariff
    st = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'SolarCharge Hub', 'city': 'Rajkot', 'latitude': 22.3, 'longitude': 70.8}).json()
    own = client.post(f"/api/v1/partners/{pid}/stations/{st['id']}", headers=admin_headers)
    assert own.status_code == 200

    tf = client.post('/api/v1/tariffs', headers=admin_headers, json={'name': 'Rajkot DC', 'selling_price': 20.0}).json()
    client.post('/api/v1/chargers', headers=admin_headers, json={'charger_id': 'CS-PART-01', 'station_id': st['id'], 'tariff_id': tf['id'], 'power_kw': 60})

    # Complete a 10 kWh session -> ₹200 revenue
    with client.websocket_connect('/ws/ocpp/CS-PART-01', subprotocols=['ocpp1.6']) as ws:
        ws.send_text(json.dumps([2, 'p1', 'StartTransaction', {'connectorId': 1, 'idTag': 'RIYA-RFID-01', 'meterStart': 0, 'timestamp': '2026-12-25T10:00:00Z'}]))
        tx = json.loads(ws.receive_text())[2]['transactionId']
        ws.send_text(json.dumps([2, 'p2', 'StopTransaction', {'transactionId': tx, 'idTag': 'RIYA-RFID-01', 'meterStop': 10000, 'timestamp': '2026-12-25T10:20:00Z', 'reason': 'Local'}]))
        json.loads(ws.receive_text())

    # Customer history includes the RFID session
    hist = client.get(f'/api/v1/customers/{cid}/history').json()
    assert len(hist['sessions']) == 1 and hist['sessions'][0]['energy_kwh'] == 10.0

    # Unverified partner cannot be settled
    blocked_set = client.post(f'/api/v1/partners/{pid}/settlements', headers=admin_headers, json={})
    assert blocked_set.status_code == 409

    # Verify partner, check report, create settlement & mark paid
    assert client.post(f'/api/v1/partners/{pid}/verify', headers=admin_headers, json={'status': 'Verified'}).status_code == 200
    report = client.get(f'/api/v1/partners/{pid}/report').json()
    assert report['gross_revenue_inr'] == 200.0
    assert report['partner_share_inr'] == 140.0  # 70%
    assert report['platform_fee_inr'] == 60.0    # 30%

    settlement = client.post(f'/api/v1/partners/{pid}/settlements', headers=admin_headers, json={})
    assert settlement.status_code == 201 and settlement.json()['partner_share_inr'] == 140.0
    paid = client.post(f"/api/v1/partners/settlements/{settlement.json()['id']}/pay", headers=admin_headers, json={'payout_reference': 'UTR-NEFT-12345'})
    assert paid.status_code == 200 and paid.json()['status'] == 'Paid'

    # ── Module F: OCPI 2.2.1 Roaming (separate from OCPP) ─────────────────────
    # Before interoperability verification, roaming MUST NOT claim operational!
    st0 = client.get('/api/v1/ocpi/status').json()
    assert st0['operational'] is False
    assert st0['interoperability_status'] == 'unverified'

    ocpi_p = client.post(
        '/api/v1/ocpi/partners',
        headers=admin_headers,
        json={'name': 'Partner eMSP', 'role': 'EMSP', 'country_code': 'IN', 'party_id': 'EMP', 'versions_url': 'https://emsp.example/ocpi/versions'},
    )
    assert ocpi_p.status_code == 201, ocpi_p.text
    ocpi_token = ocpi_p.json()['credentials_token']
    ocpi_pid = ocpi_p.json()['id']

    # Unauthenticated OCPI protocol request rejected
    assert client.get('/ocpi/versions').status_code == 401

    # Authenticated OCPI 2.2.1 endpoints project ChargerSetu locations & tariffs
    ocpi_hdrs = {'Authorization': f'Token {ocpi_token}'}
    ver = client.get('/ocpi/versions', headers=ocpi_hdrs)
    assert ver.status_code == 200 and ver.json()['status_code'] == 1000
    locs = client.get('/ocpi/2.2.1/locations', headers=ocpi_hdrs).json()['data']
    assert any(l['name'] == 'SolarCharge Hub' for l in locs)
    tars = client.get('/ocpi/2.2.1/tariffs', headers=ocpi_hdrs).json()['data']
    assert len(tars) >= 1

    # Tokens, Sessions, CDRs
    tok = client.post('/api/v1/ocpi/tokens', headers=admin_headers, json={'party_id': 'EMP', 'uid': 'OCPI-TOK-01', 'token_type': 'RFID', 'issuer': 'Partner eMSP'})
    assert tok.status_code == 201
    assert client.post('/api/v1/ocpi/tokens/OCPI-TOK-01/authorize', headers=admin_headers).json()['allowed'] == 'ALLOWED'

    osess = client.post('/api/v1/ocpi/sessions', headers=admin_headers, json={'party_id': 'EMP', 'location_id': f"LOC-{st['id']}", 'evse_uid': 'CS-PART-01', 'token_uid': 'OCPI-TOK-01', 'kwh': 8.5}).json()
    cdr = client.post('/api/v1/ocpi/cdrs', headers=admin_headers, json={'party_id': 'EMP', 'ocpi_session_id': osess['ocpi_session_id'], 'token_uid': 'OCPI-TOK-01', 'location_id': f"LOC-{st['id']}", 'evse_uid': 'CS-PART-01', 'total_energy_kwh': 8.5, 'total_time_hours': 0.5, 'total_cost_excl_vat': 170.0})
    assert cdr.status_code == 201 and cdr.json()['total_cost_incl_vat'] == 200.6

    # Interoperability still unverified until explicit verification
    assert client.get('/api/v1/ocpi/status').json()['operational'] is False
    assert client.post(f'/api/v1/ocpi/partners/{ocpi_pid}/verify-interoperability', headers=admin_headers, json={'verified': True, 'note': 'Passed OCPI 2.2.1 interop suite'}).status_code == 200
    assert client.get('/api/v1/ocpi/status').json()['operational'] is True

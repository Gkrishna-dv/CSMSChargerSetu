"""Step 4 Module D tests: Tariffs (kWh, minute, session, idle, ToU schedule, station), tax, invoices."""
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
            json={'username': 'admin_bill', 'full_name': 'Bill Admin', 'password': 'StrongAdminPassword!123', 'setup_code': 'test-setup-code-123456'},
        )
        assert r.status_code == 201
        return {'X-CSRF-Token': r.json()['csrf_token']}
    for uname in ('admin_test', 'admin_step3', 'admin_step4', 'admin_wa', 'admin_bill'):
        r = client.post('/api/v1/auth/login', json={'username': uname, 'password': 'StrongAdminPassword!123'})
        if r.status_code == 200:
            return {'X-CSRF-Token': r.json()['csrf_token']}
    raise AssertionError('Auth failed')


def test_tariff_schedules_billing_and_gst_invoice(client: TestClient, admin_headers: dict[str, str]):
    st = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'Billing Plaza', 'city': 'Vadodara'}).json()
    # Station-based tariff with kWh, per-minute, session fee, idle fee & 18% GST
    tf = client.post(
        '/api/v1/tariffs',
        headers=admin_headers,
        json={
            'name': 'Vadodara Complex Tariff',
            'station_id': st['id'],
            'selling_price': 18.0,
            'per_minute_rate': 1.0,
            'session_fee': 15.0,
            'idle_fee_per_min': 2.0,
            'idle_grace_minutes': 5,
            'gst_percent': 18.0,
        },
    )
    assert tf.status_code == 201, tf.text
    tid = tf.json()['id']

    # Add off-peak night schedule (22:00 - 06:00) -> ₹12/kWh
    sch = client.post(
        f'/api/v1/tariffs/{tid}/schedules',
        headers=admin_headers,
        json={'name': 'Off-Peak Night', 'days_of_week': '0,1,2,3,4,5,6', 'start_hour': 22, 'end_hour': 6, 'per_kwh_rate': 12.0, 'per_minute_rate': 0.5},
    )
    assert sch.status_code == 201, sch.text

    # Register charger at station (inherits station tariff automatically via resolve_tariff_for_charger)
    client.post('/api/v1/chargers', headers=admin_headers, json={'charger_id': 'CS-BILL-01', 'station_id': st['id'], 'power_kw': 60})

    # Daytime billing preview: 10 kWh * 18 = 180, 20 min * 1 = 20, session fee = 15, idle (15-5)*2 = 20 -> subtotal = 235
    # 18% GST on 235 = 42.30 -> total = 277.30
    day_bill = client.post(
        '/api/v1/billing/preview',
        headers=admin_headers,
        json={'charger_id': 'CS-BILL-01', 'energy_kwh': 10.0, 'duration_minutes': 20.0, 'idle_minutes': 15.0, 'started_at': '2026-12-25T14:00:00Z'},
    ).json()
    assert day_bill['schedule_applied'] == ''
    assert day_bill['subtotal_inr'] == 235.0
    assert day_bill['tax_inr'] == 42.3
    assert day_bill['cgst_inr'] == 21.15 and day_bill['sgst_inr'] == 21.15
    assert day_bill['total_inr'] == 277.3

    # Nighttime ToU schedule billing preview: 10 * 12 = 120, 20 * 0.5 = 10, session = 15, idle = 0 -> subtotal = 145
    night_bill = client.post(
        '/api/v1/billing/preview',
        headers=admin_headers,
        json={'charger_id': 'CS-BILL-01', 'energy_kwh': 10.0, 'duration_minutes': 20.0, 'idle_minutes': 3.0, 'started_at': '2026-12-25T23:30:00Z'},
    ).json()
    assert night_bill['schedule_applied'] == 'Off-Peak Night'
    assert night_bill['subtotal_inr'] == 145.0

    # Complete a real OCPP session and generate GST invoice
    client.post('/api/v1/rfid', headers=admin_headers, json={'name': 'Invoice Driver', 'tag': 'INV-TAG-1', 'phone': '+919876599999'})
    with client.websocket_connect('/ws/ocpp/CS-BILL-01', subprotocols=['ocpp1.6']) as ws:
        ws.send_text(json.dumps([2, 'b1', 'StartTransaction', {'connectorId': 1, 'idTag': 'INV-TAG-1', 'meterStart': 0, 'timestamp': '2026-12-25T12:00:00Z'}]))
        tx = json.loads(ws.receive_text())[2]['transactionId']
        ws.send_text(json.dumps([2, 'b2', 'StopTransaction', {'transactionId': tx, 'idTag': 'INV-TAG-1', 'meterStop': 10000, 'timestamp': '2026-12-25T12:20:00Z', 'reason': 'Local'}]))
        json.loads(ws.receive_text())

    sess = client.get('/api/v1/sessions?charger_id=CS-BILL-01').json()[0]
    inv = client.post(f"/api/v1/invoices/from-session/{sess['transaction_id']}", headers=admin_headers, json={'idle_minutes': 15.0})
    assert inv.status_code == 201, inv.text
    inv_data = inv.json()
    assert inv_data['invoice_no'].startswith('CSINV-')
    assert inv_data['total_inr'] == 277.3

    rev = client.get('/api/v1/analytics/revenue-breakdown').json()
    assert rev['invoiced_total_inr'] >= 277.3
    assert rev['invoiced_tax_inr'] >= 42.3

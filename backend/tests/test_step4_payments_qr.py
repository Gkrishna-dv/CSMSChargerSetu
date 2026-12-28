"""Step 4 Module A & B tests: Payments, Wallets, Refunds, Reconciliation, Webhooks & QR Charging."""
from __future__ import annotations

import hashlib
import hmac
import json
import threading

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.payment_gateway import compute_payment_signature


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
                'username': 'admin_step4',
                'full_name': 'Step 4 Admin',
                'password': 'StrongAdminPassword!123',
                'setup_code': 'test-setup-code-123456',
            },
        )
        assert r.status_code == 201, r.text
        return {'X-CSRF-Token': r.json()['csrf_token']}
    for uname in ('admin_test', 'admin_step3', 'admin_step4'):
        r = client.post('/api/v1/auth/login', json={'username': uname, 'password': 'StrongAdminPassword!123'})
        if r.status_code == 200:
            return {'X-CSRF-Token': r.json()['csrf_token']}
    raise AssertionError('Could not authenticate test admin')


def test_qr_payment_verification_webhook_wallet_and_refund(client: TestClient, admin_headers: dict[str, str]):
    # Configure test sandbox gateway secrets cleanly
    old_key = settings.payment_gateway_key_id
    old_sec = settings.payment_gateway_key_secret
    old_wh = settings.razorpay_webhook_secret
    settings.payment_gateway_key_id = 'rzp_test_key'
    settings.payment_gateway_key_secret = 'rzp_test_secret_12345'
    settings.razorpay_webhook_secret = 'wh_test_secret_98765'

    try:
        st = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'QR Pay Hub', 'city': 'Ahmedabad'}).json()
        client.post(
            '/api/v1/chargers',
            headers=admin_headers,
            json={'charger_id': 'CS-QR-001', 'station_id': st['id'], 'power_kw': 60, 'connector_count': 2},
        )

        # 1. Public QR endpoint returns charger info, connectors, and payment methods
        qr_info = client.get('/api/v1/public/chargers/CS-QR-001')
        assert qr_info.status_code == 200
        assert 'Google Pay' in qr_info.json()['charger']['payment_methods']
        assert len(qr_info.json()['charger']['connectors']) == 2

        # 2. Create UPI payment order
        order_res = client.post(
            '/api/v1/public/payment-orders',
            json={'charger_id': 'CS-QR-001', 'mobile': '+919876500001', 'billing_mode': 'amount', 'value': 150, 'payment_method': 'Google Pay'},
        )
        assert order_res.status_code == 201, order_res.text
        order = order_res.json()
        oid = order['order_id']
        gw_oid = order['gateway_order_id']

        # 3. Unverified payment MUST be rejected (never mark Paid without signature!)
        bad_verify = client.post(
            f'/api/v1/public/payment-orders/{oid}/verify',
            json={'gateway_payment_id': 'pay_fake', 'gateway_signature': 'invalid_sig'},
        )
        assert bad_verify.status_code == 403

        # 4. Valid HMAC signature verifies payment & dispatches RemoteStartTransaction to connected charger
        with client.websocket_connect('/ws/ocpp/CS-QR-001', subprotocols=['ocpp1.6']) as ws:
            gw_pid = 'pay_sbx_verified_01'
            good_sig = compute_payment_signature(gw_oid, gw_pid, settings.payment_gateway_key_secret)
            holder: dict = {}

            def _verify():
                holder['resp'] = client.post(
                    f'/api/v1/public/payment-orders/{oid}/verify',
                    json={'gateway_payment_id': gw_pid, 'gateway_signature': good_sig, 'connector_no': 1},
                )

            t = threading.Thread(target=_verify)
            t.start()
            call = json.loads(ws.receive_text())
            assert call[0] == 2 and call[2] == 'RemoteStartTransaction'
            id_tag = call[3]['idTag']
            assert len(id_tag) <= 20
            ws.send_text(json.dumps([3, call[1], {'status': 'Accepted'}]))
            t.join(timeout=5)

            assert holder['resp'].status_code == 200
            vres = holder['resp'].json()
            assert vres['payment_status'] == 'Paid'
            assert vres['verified_via'] == 'gateway_signature'
            assert vres['session_status'] == 'Starting'
            sid = vres['session_id']
            access_token = vres['session_access_token']

            # Charger confirms StartTransaction -> transitions session to Charging
            ws.send_text(json.dumps([2, 'qr-st-1', 'StartTransaction', {'connectorId': 1, 'idTag': id_tag, 'meterStart': 0}]))
            st_conf = json.loads(ws.receive_text())
            assert st_conf[2]['idTagInfo']['status'] == 'Accepted'
            tx_int = st_conf[2]['transactionId']

            # Customer checks live session status via QR access token (no app install!)
            live = client.get(f'/api/v1/public/sessions/{sid}?token={access_token}')
            assert live.status_code == 200
            assert live.json()['session']['status'] == 'Charging'

            # Customer triggers RemoteStop via public token
            stop_holder: dict = {}
            def _stop():
                stop_holder['resp'] = client.post(f'/api/v1/public/sessions/{sid}/stop?token={access_token}')
            t2 = threading.Thread(target=_stop)
            t2.start()
            stop_call = json.loads(ws.receive_text())
            assert stop_call[0] == 2 and stop_call[2] == 'RemoteStopTransaction' and stop_call[3]['transactionId'] == tx_int
            ws.send_text(json.dumps([3, stop_call[1], {'status': 'Accepted'}]))
            t2.join(timeout=5)
            assert stop_holder['resp'].status_code == 200 and stop_holder['resp'].json()['confirmed'] is True

        # 5. Verified webhook flow + invalid webhook rejection
        order2 = client.post(
            '/api/v1/public/payment-orders',
            json={'charger_id': 'CS-QR-001', 'mobile': '+919876500002', 'billing_mode': 'amount', 'value': 100, 'payment_method': 'PhonePe'},
        ).json()
        wh_body = json.dumps({'event': 'payment.captured', 'payload': {'payment': {'entity': {'id': 'pay_wh_01', 'order_id': order2['gateway_order_id']}}}}).encode('utf-8')
        assert client.post('/api/v1/public/webhooks/payment', content=wh_body, headers={'X-Razorpay-Signature': 'bad'}).status_code == 403
        wh_sig = hmac.new(settings.razorpay_webhook_secret.encode('utf-8'), wh_body, hashlib.sha256).hexdigest()
        wh_ok = client.post('/api/v1/public/webhooks/payment', content=wh_body, headers={'X-Razorpay-Signature': wh_sig})
        assert wh_ok.status_code == 200 and wh_ok.json()['status'] == 'processed'
        # Idempotent replay
        wh_dup = client.post('/api/v1/public/webhooks/payment', content=wh_body, headers={'X-Razorpay-Signature': wh_sig})
        assert wh_dup.status_code == 200 and wh_dup.json()['status'] == 'already_processed'

        # 6. Wallet payment: insufficient balance -> 402, credit -> Paid, refund -> balance restored
        w_order = client.post(
            '/api/v1/public/payment-orders',
            json={'charger_id': 'CS-QR-001', 'mobile': '+919876500003', 'billing_mode': 'amount', 'value': 80, 'payment_method': 'Wallet'},
        ).json()
        assert client.post(f"/api/v1/public/payment-orders/{w_order['order_id']}/verify", json={}).status_code == 402

        wallet = client.post('/api/v1/wallets', headers=admin_headers, json={'driver_name': 'Wallet Driver', 'mobile': '+919876500003'}).json()
        cred = client.post(f"/api/v1/wallets/{wallet['id']}/credit", headers=admin_headers, json={'amount': 200, 'reference': 'UPI-TOPUP'})
        assert cred.status_code == 200 and cred.json()['balance'] == 200.0

        w_pay = client.post(f"/api/v1/public/payment-orders/{w_order['order_id']}/verify", json={})
        assert w_pay.status_code == 200 and w_pay.json()['verified_via'] == 'wallet_debit'

        # Refund 50 back to wallet
        ref = client.post(
            f"/api/v1/payments/orders/{w_order['order_id']}/refund",
            headers=admin_headers,
            json={'amount_inr': 50, 'reason': 'Partial session unused', 'destination': 'wallet'},
        )
        assert ref.status_code == 201 and ref.json()['order_status'] == 'PartiallyRefunded'
        txs = client.get(f"/api/v1/wallets/{wallet['id']}/transactions").json()
        assert txs[0]['balance_after'] == 170.0  # 200 - 80 + 50

        # 7. Reconciliation check
        rec_mark = client.post(f"/api/v1/payments/orders/{oid}/reconcile", headers=admin_headers)
        assert rec_mark.status_code == 200
        recon = client.get('/api/v1/payments/reconciliation').json()
        assert recon['paid_orders'] >= 3
        assert recon['gross_inr'] >= 330.0
        assert recon['refunded_inr'] >= 50.0
        assert recon['reconciled_orders'] >= 1
    finally:
        settings.payment_gateway_key_id = old_key
        settings.payment_gateway_key_secret = old_sec
        settings.razorpay_webhook_secret = old_wh

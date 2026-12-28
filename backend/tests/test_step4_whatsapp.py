"""Step 4 Module C tests: Official WhatsApp Business API & Meta webhook validation."""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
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
            json={'username': 'admin_wa', 'full_name': 'WA Admin', 'password': 'StrongAdminPassword!123', 'setup_code': 'test-setup-code-123456'},
        )
        assert r.status_code == 201
        return {'X-CSRF-Token': r.json()['csrf_token']}
    for uname in ('admin_test', 'admin_step3', 'admin_step4', 'admin_wa'):
        r = client.post('/api/v1/auth/login', json={'username': uname, 'password': 'StrongAdminPassword!123'})
        if r.status_code == 200:
            return {'X-CSRF-Token': r.json()['csrf_token']}
    raise AssertionError('Auth failed')


def test_whatsapp_honest_delivery_and_meta_webhook(client: TestClient, admin_headers: dict[str, str]):
    old_verify = settings.whatsapp_verify_token
    old_secret = settings.whatsapp_app_secret
    old_phone_id = settings.whatsapp_phone_number_id
    old_token = settings.whatsapp_access_token

    settings.whatsapp_verify_token = 'cs_meta_verify_token'
    settings.whatsapp_app_secret = 'cs_meta_app_secret'
    settings.whatsapp_phone_number_id = ''
    settings.whatsapp_access_token = ''

    try:
        st = client.post('/api/v1/stations', headers=admin_headers, json={'name': 'WA Hub', 'city': 'Surat'}).json()
        client.post('/api/v1/chargers', headers=admin_headers, json={'charger_id': 'CS-WA-001', 'station_id': st['id'], 'power_kw': 30})

        # 1. Without Meta credentials, send MUST NOT simulate successful delivery
        send_res = client.post(
            '/api/v1/whatsapp/send',
            headers=admin_headers,
            json={'mobile_numbers': '+919999900001', 'message': 'Test hello'},
        )
        assert send_res.status_code == 200
        assert send_res.json()['delivered_count'] == 0
        assert send_res.json()['status'] == 'not_configured'

        # 2. Structured notification for session_completed also stays honest
        notif = client.post(
            '/api/v1/whatsapp/notify',
            headers=admin_headers,
            json={
                'recipient': '+919999900001',
                'event_type': 'session_completed',
                'charger_id': 'CS-WA-001',
                'session_id': 'TXN-100',
                'energy_kwh': 15.2,
                'amount_inr': 304.0,
            },
        )
        assert notif.status_code == 200
        assert notif.json()['delivered'] is False
        assert '15.200 kWh' in notif.json()['message']

        # 3. Template CRUD
        tpl = client.post(
            '/api/v1/whatsapp/templates',
            headers=admin_headers,
            json={'name': 'session_receipt_v1', 'category': 'UTILITY', 'body_preview': 'Session {{1}} complete: {{2}} kWh.'},
        )
        assert tpl.status_code == 201

        # 4. Meta webhook GET verification
        bad_ch = client.get('/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=12345')
        assert bad_ch.status_code == 403
        ok_ch = client.get('/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=cs_meta_verify_token&hub.challenge=987654')
        assert ok_ch.status_code == 200 and ok_ch.text == '987654'

        # 5. Meta webhook POST signature validation & QR charger extraction
        payload = {
            'object': 'whatsapp_business_account',
            'entry': [{
                'changes': [{
                    'value': {
                        'messages': [{
                            'from': '919999900001',
                            'id': 'wamid.test.1',
                            'text': {'body': 'I want to use charger CS-WA-001'},
                        }]
                    }
                }]
            }],
        }
        raw = json.dumps(payload).encode('utf-8')
        assert client.post('/api/v1/webhooks/whatsapp', content=raw, headers={'X-Hub-Signature-256': 'sha256=deadbeef'}).status_code == 403

        sig = 'sha256=' + hmac.new(settings.whatsapp_app_secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()
        wh = client.post('/api/v1/webhooks/whatsapp', content=raw, headers={'X-Hub-Signature-256': sig})
        assert wh.status_code == 200, wh.text
        handled = wh.json()['handled']
        assert len(handled) == 1
        assert handled[0]['charger_id'] == 'CS-WA-001'
        assert handled[0]['charger_found'] is True
        assert handled[0]['reply_delivered'] is False
        assert '/qr/CS-WA-001' in handled[0]['qr_link']

        logs = client.get('/api/v1/whatsapp/logs', headers=admin_headers).json()
        assert any(l['direction'] == 'inbound' and l['charger_id'] == 'CS-WA-001' for l in logs)
    finally:
        settings.whatsapp_verify_token = old_verify
        settings.whatsapp_app_secret = old_secret
        settings.whatsapp_phone_number_id = old_phone_id
        settings.whatsapp_access_token = old_token

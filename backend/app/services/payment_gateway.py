"""Configurable payment gateway adapter (sandbox & production separated, strict HMAC verification)."""
from __future__ import annotations

import hashlib
import hmac
from secrets import token_hex
from typing import Any

import httpx

from ..core.config import settings

SUPPORTED_PAYMENT_METHODS = (
    'UPI',
    'Google Pay',
    'PhonePe',
    'Paytm',
    'Paytm UPI',
    'BHIM',
    'Amazon Pay UPI',
    'CRED UPI',
    'Debit Card',
    'Credit Card',
    'Card',
    'Net Banking',
    'Wallet',
)


def gateway_status() -> dict[str, Any]:
    mode = (settings.payment_gateway_mode or 'sandbox').strip().lower()
    if mode not in {'sandbox', 'production'}:
        mode = 'sandbox'
    provider = (settings.payment_gateway_provider or 'razorpay').strip().lower()
    key_id = (settings.payment_gateway_key_id or '').strip()
    key_secret = (settings.payment_gateway_key_secret or '').strip()
    credentials_configured = bool(key_id and key_secret)
    key_mode_mismatch = (
        (mode == 'sandbox' and key_id.startswith('rzp_live_'))
        or (mode == 'production' and key_id.startswith('rzp_test_'))
    )
    webhook_configured = bool(settings.razorpay_webhook_secret)
    return {
        'provider': provider,
        'mode': mode,
        'credentials_configured': credentials_configured and not key_mode_mismatch,
        'key_mode_mismatch': key_mode_mismatch,
        'webhook_configured': webhook_configured,
        'supported_methods': list(SUPPORTED_PAYMENT_METHODS),
    }


def compute_payment_signature(gateway_order_id: str, gateway_payment_id: str, secret: str) -> str:
    msg = f'{gateway_order_id}|{gateway_payment_id}'.encode('utf-8')
    return hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()


def verify_payment_signature(gateway_order_id: str, gateway_payment_id: str, signature: str) -> tuple[bool, str]:
    """Verify HMAC-SHA256 gateway payment signature. Never approves without a configured secret and matching signature."""
    secret = (settings.payment_gateway_key_secret or '').strip()
    if not secret:
        return False, 'Payment gateway credentials are not configured; cannot verify external payment.'
    if not gateway_order_id or not gateway_payment_id or not signature:
        return False, 'Missing gateway_order_id, gateway_payment_id, or signature.'
    expected = compute_payment_signature(gateway_order_id, gateway_payment_id, secret)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        return False, 'Payment signature verification failed.'
    return True, 'verified'


def verify_webhook_signature(raw_body: bytes, signature: str) -> tuple[bool, str]:
    """Verify Razorpay/gateway webhook HMAC-SHA256 signature."""
    secret = (settings.razorpay_webhook_secret or '').strip()
    if not secret:
        return False, 'Payment webhook secret is not configured.'
    if not signature:
        return False, 'Missing webhook signature header.'
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.strip().lower()):
        return False, 'Invalid webhook signature.'
    return True, 'verified'


async def create_gateway_order(
    order_id: str,
    amount_inr: float,
    mobile: str,
    payment_method: str,
    base_url: str = '',
) -> dict[str, Any]:
    """Create a gateway order via configured provider or return structured pending order metadata.

    Only contacts the live Razorpay API when mode=='production' or valid credentials are configured
    and remote calls succeed; never marks an order as paid.
    """
    info = gateway_status()
    mode = info['mode']
    provider = info['provider']
    amount_paise = int(round(amount_inr * 100))

    if provider == 'razorpay' and info['credentials_configured'] and payment_method != 'Wallet':
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    'https://api.razorpay.com/v1/orders',
                    auth=(settings.payment_gateway_key_id, settings.payment_gateway_key_secret),
                    json={
                        'amount': amount_paise,
                        'currency': 'INR',
                        'receipt': order_id,
                        'notes': {'mobile': mobile, 'method': payment_method},
                    },
                )
                if resp.status_code in (200, 201):
                    data = resp.json()
                    gw_id = str(data.get('id', ''))
                    return {
                        'gateway_provider': provider,
                        'gateway_mode': mode,
                        'gateway_key_id': settings.payment_gateway_key_id.strip(),
                        'gateway_order_id': gw_id,
                        'payment_link_url': f'{base_url}/qr-pay/{order_id}?gw_order={gw_id}' if base_url else f'/qr-pay/{order_id}?gw_order={gw_id}',
                        'live_gateway_created': True,
                        'checkout_ready': True,
                    }
        except Exception:
            pass

    prefix = 'order_sbx_' if mode == 'sandbox' else 'order_prd_'
    gw_id = f'{prefix}{token_hex(6)}'
    link_base = base_url.rstrip('/') if base_url else ''
    return {
        'gateway_provider': provider,
        'gateway_mode': mode,
        'gateway_key_id': '',
        'gateway_order_id': gw_id,
        'payment_link_url': f'{link_base}/qr-pay/{order_id}?gw_order={gw_id}',
        'live_gateway_created': False,
        'checkout_ready': False,
    }


async def issue_gateway_refund(gateway_payment_id: str, amount_inr: float, reason: str = '') -> dict[str, Any]:
    """Dispatch refund to configured gateway in production, or record sandbox verified refund."""
    info = gateway_status()
    if info['provider'] == 'razorpay' and info['credentials_configured'] and info['mode'] == 'production' and gateway_payment_id:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f'https://api.razorpay.com/v1/payments/{gateway_payment_id}/refund',
                    auth=(settings.payment_gateway_key_id, settings.payment_gateway_key_secret),
                    json={'amount': int(round(amount_inr * 100)), 'notes': {'reason': reason}},
                )
                if resp.status_code in (200, 201):
                    data = resp.json()
                    return {'status': 'Processed', 'gateway_refund_id': str(data.get('id', '')), 'live': True}
                return {'status': 'Failed', 'gateway_refund_id': '', 'detail': resp.text[:300], 'live': True}
        except Exception as exc:
            return {'status': 'Failed', 'gateway_refund_id': '', 'detail': str(exc), 'live': True}

    if not info['credentials_configured']:
        return {'status': 'Pending', 'gateway_refund_id': '', 'detail': 'Gateway credentials not configured; refund queued for manual/gateway processing.', 'live': False}

    return {'status': 'Processed', 'gateway_refund_id': f'rfnd_sbx_{token_hex(6)}', 'live': False}

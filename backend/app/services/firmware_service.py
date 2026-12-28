"""Firmware storage, SHA-256 integrity validation, and signed download URLs."""
from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
import secrets

from ..core.config import settings

FIRMWARE_STORAGE_DIR = Path(__file__).resolve().parents[2] / 'storage' / 'firmware'
ALLOWED_FIRMWARE_EXTENSIONS = {'.bin', '.fw', '.img', '.tar', '.tar.gz', '.zip', '.hex', '.upd'}
MAX_FIRMWARE_BYTES = 50 * 1024 * 1024  # 50 MiB


def validate_firmware_bytes(filename: str, content: bytes, expected_sha256: str = '') -> tuple[str, int, str | None]:
    """Validate firmware file size, extension, non-empty content, and SHA-256 checksum.

    Returns (sha256_hex, size_bytes, error_message_or_none).
    """
    if not content:
        return '', 0, 'Firmware file is empty.'
    if len(content) > MAX_FIRMWARE_BYTES:
        return '', len(content), 'Firmware file exceeds 50 MiB limit.'

    clean_name = Path(filename or '').name.lower()
    if not clean_name or not any(clean_name.endswith(ext) for ext in ALLOWED_FIRMWARE_EXTENSIONS):
        return '', len(content), f'Unsupported firmware file format ({clean_name or "unknown"}). Allowed: {", ".join(sorted(ALLOWED_FIRMWARE_EXTENSIONS))}.'

    digest = hashlib.sha256(content).hexdigest()
    if expected_sha256.strip():
        if not hmac.compare_digest(digest.lower(), expected_sha256.strip().lower()):
            return digest, len(content), f'SHA-256 checksum mismatch: expected {expected_sha256.strip()}, got {digest}.'
    return digest, len(content), None


def get_firmware_storage_dir() -> Path:
    if settings.firmware_storage_dir:
        return Path(settings.firmware_storage_dir)
    return FIRMWARE_STORAGE_DIR


def save_firmware_file(charger_id: str, filename: str, content: bytes, sha256_hex: str) -> Path:
    """Persist firmware binary safely under the configured firmware storage directory."""
    target_dir = get_firmware_storage_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_charger = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in charger_id)
    safe_name = Path(filename or 'firmware.bin').name
    target = target_dir / f'{safe_charger}_{sha256_hex[:12]}_{safe_name}'
    target.write_bytes(content)
    return target


def verify_stored_firmware_integrity(storage_path: str, expected_sha256: str) -> bool:
    if not storage_path or not expected_sha256:
        return False
    p = Path(storage_path)
    if not p.is_file():
        return False
    actual = hashlib.sha256(p.read_bytes()).hexdigest()
    return hmac.compare_digest(actual.lower(), expected_sha256.lower())


def generate_download_token() -> str:
    return secrets.token_urlsafe(24)


def build_firmware_download_url(firmware_id: int, token: str, base_url: str = '') -> str:
    base = (base_url or '').strip().rstrip('/')
    path = f'/api/v1/upgrade/firmware-files/{firmware_id}/download?token={token}'
    return f'{base}{path}' if base else path

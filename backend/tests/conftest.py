"""Shared pytest fixtures for ChargerSetu Step 2 backend tests."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Add backend/ to sys.path so `app` imports cleanly.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use a fresh temporary SQLite database per test session (never touches dev DB).
_TMP_DB = Path(tempfile.mkdtemp(prefix='chargersetu_test_')) / 'test.db'
os.environ['DATABASE_URL'] = f'sqlite+aiosqlite:///{_TMP_DB.as_posix()}'
os.environ['INITIAL_ADMIN_SETUP_TOKEN'] = 'test-setup-code-123456'
os.environ['OCPP_ALLOW_UNREGISTERED'] = 'false'
os.environ['OCPP_REQUIRE_SECRET'] = 'false'
os.environ['OCPP_COMMAND_TIMEOUT_SECONDS'] = '2.0'

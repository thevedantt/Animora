import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

# Must be set before the app is imported, so all tests use the test database and test issuer.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://localhost:5432/animora_test"
)
os.environ.setdefault("CLERK_FRONTEND_API_URL", "https://test-frontend.clerk.accounts.dev")
# The API tests feed one canned reply per call, which matches the single-prompt pipeline.
os.environ.setdefault("SCRIPT_PIPELINE", "single")

from app.core import auth  # noqa: E402
from tests.auth_helpers import FakeJWKSClient  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated_test_database():
    """Make sure the test database has every migration applied before any test runs."""
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")


@pytest.fixture(autouse=True)
def fake_clerk_keys(monkeypatch):
    """Every test verifies tokens against the local test key, never against Clerk."""
    monkeypatch.setattr(auth, "_jwks_client", lambda: FakeJWKSClient())

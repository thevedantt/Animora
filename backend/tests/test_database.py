from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.db import session as db_session
from app.main import app

client = TestClient(app)
BACKEND_DIR = Path(__file__).resolve().parent.parent


def _alembic_config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def test_health_db_reports_connected():
    response = client.get("/api/v1/health/db")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_health_db_returns_503_when_database_is_down(monkeypatch):
    # Port 1 has no PostgreSQL server, so the connection is refused.
    unreachable = db_session.make_engine("postgresql+psycopg://localhost:1/none")
    monkeypatch.setattr(db_session, "engine", unreachable)

    response = client.get("/api/v1/health/db")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


def test_get_db_yields_working_session():
    session_iter = db_session.get_db()
    session = next(session_iter)
    try:
        assert session.execute(text("SELECT 1")).scalar() == 1
    finally:
        session_iter.close()


def test_migrations_upgrade_and_downgrade_cleanly():
    config = _alembic_config()

    command.upgrade(config, "head")
    tables = inspect(db_session.engine).get_table_names()
    assert "alembic_version" in tables

    command.downgrade(config, "base")
    # Alembic keeps its version table but empties it when fully downgraded.
    with db_session.engine.connect() as connection:
        versions = connection.execute(text("SELECT version_num FROM alembic_version")).all()
    assert versions == []

    command.upgrade(config, "head")  # leave the test DB migrated for other runs

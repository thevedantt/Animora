from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "animora-api"
    assert body["version"] == "0.1.0"


def test_health_cors_allows_frontend_origin():
    response = client.get(
        "/api/v1/health", headers={"Origin": "http://localhost:3000"}
    )

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_health_cors_blocks_other_origins():
    response = client.get(
        "/api/v1/health", headers={"Origin": "https://evil.example"}
    )

    assert "access-control-allow-origin" not in response.headers

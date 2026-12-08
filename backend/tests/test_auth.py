import time

import jwt
from fastapi.testclient import TestClient

from app.core import auth
from app.main import app
from tests.auth_helpers import OTHER_PRIVATE_KEY, auth_header, make_token

client = TestClient(app)


def test_me_without_token_returns_401():
    response = client.get("/api/v1/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Missing bearer token"


def test_me_with_garbage_token_returns_401():
    response = client.get("/api/v1/me", headers=auth_header("not-a-jwt"))

    assert response.status_code == 401


def test_me_with_expired_token_returns_401():
    response = client.get("/api/v1/me", headers=auth_header(make_token(lifetime=-60)))

    assert response.status_code == 401


def test_me_with_wrong_issuer_returns_401():
    token = make_token(issuer="https://someone-else.example")

    response = client.get("/api/v1/me", headers=auth_header(token))

    assert response.status_code == 401


def test_me_with_token_signed_by_unknown_key_returns_401():
    token = make_token(key=OTHER_PRIVATE_KEY)

    response = client.get("/api/v1/me", headers=auth_header(token))

    assert response.status_code == 401


def test_me_returns_503_when_clerk_keys_unreachable(monkeypatch):
    class _Unreachable:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("cannot reach Clerk")

    monkeypatch.setattr(auth, "_jwks_client", lambda: _Unreachable())

    response = client.get("/api/v1/me", headers=auth_header(make_token()))

    assert response.status_code == 503


def test_me_with_valid_token_creates_user_once():
    sub = f"user_{time.time_ns()}"  # unique per run so the test database stays clean
    headers = auth_header(make_token(sub=sub))

    first = client.get("/api/v1/me", headers=headers)
    second = client.get("/api/v1/me", headers=headers)

    assert first.status_code == 200
    assert first.json()["clerk_user_id"] == sub
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]  # same local user, not a duplicate

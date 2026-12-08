"""Test helpers for Clerk-style tokens. Uses a local key pair instead of calling Clerk."""

import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import get_settings

ISSUER = get_settings().clerk_frontend_api_url
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeSigningKey:
    key = PRIVATE_KEY.public_key()


class FakeJWKSClient:
    def get_signing_key_from_jwt(self, token):
        return FakeSigningKey()


def make_token(sub="user_test_123", issuer=ISSUER, lifetime=300, key=PRIVATE_KEY) -> str:
    now = int(time.time())
    claims = {"sub": sub, "iss": issuer, "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, key, algorithm="RS256")


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}

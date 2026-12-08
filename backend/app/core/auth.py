import logging
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings

log = logging.getLogger(__name__)

bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache
def _jwks_client() -> jwt.PyJWKClient:
    # Clerk publishes its public signing keys here. PyJWT caches them after the first fetch.
    jwks_url = f"{get_settings().clerk_frontend_api_url}/.well-known/jwks.json"
    return jwt.PyJWKClient(jwks_url, cache_keys=True)


def verify_clerk_token(token: str) -> dict:
    """Return the token's claims if the signature, expiry and issuer are valid."""
    try:
        signing_key = _jwks_client().get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=get_settings().clerk_frontend_api_url,
            options={"require": ["exp", "iat", "sub", "iss"]},
            leeway=30,  # tolerate a few seconds of clock skew between this machine and Clerk
        )
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        ) from exc
    except jwt.PyJWTError as exc:
        log.warning("rejected token: %s: %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_clerk_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    """FastAPI dependency: returns the Clerk user ID of the caller, or raises 401."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_clerk_token(credentials.credentials)["sub"]

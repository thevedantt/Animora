from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.db import session as db_session

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "animora-api",
        "version": get_settings().app_version,
    }


@router.get("/health/db")
def health_db() -> JSONResponse:
    # Looked up at call time so tests can swap the engine.
    if db_session.database_is_reachable():
        return JSONResponse({"status": "ok", "database": "connected"})
    return JSONResponse(
        {"status": "error", "database": "unavailable"}, status_code=503
    )

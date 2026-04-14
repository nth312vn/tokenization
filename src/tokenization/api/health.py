"""Health check API endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from tokenization.core.vault import get_vault_client
from tokenization.db.connection import _admin_db, _token_db
from tokenization.services import create_cache_service


class HealthCheck(BaseModel):
    """Health check result."""

    status: str
    message: str | None = None


class HealthResponse(BaseModel):
    """Health response."""

    status: str
    version: str = "1.0.0"
    checks: dict[str, HealthCheck]
    timestamp: datetime


router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    checks = {}

    # Check Admin DB
    if _admin_db:
        try:
            healthy = await _admin_db.health_check()
            checks["admin_db"] = HealthCheck(
                status="healthy" if healthy else "unhealthy",
                message=None if healthy else "Connection failed",
            )
        except Exception as e:
            checks["admin_db"] = HealthCheck(
                status="unhealthy",
                message=str(e),
            )
    else:
        checks["admin_db"] = HealthCheck(
            status="not_initialized",
            message="Database not initialized",
        )

    # Check Token DB
    if _token_db:
        try:
            healthy = await _token_db.health_check()
            checks["tokenization_db"] = HealthCheck(
                status="healthy" if healthy else "unhealthy",
                message=None if healthy else "Connection failed",
            )
        except Exception as e:
            checks["tokenization_db"] = HealthCheck(
                status="unhealthy",
                message=str(e),
            )
    else:
        checks["tokenization_db"] = HealthCheck(
            status="not_initialized",
            message="Database not initialized",
        )

    # Check Vault
    try:
        vault = get_vault_client()
        healthy = await vault.health_check()
        checks["vault"] = HealthCheck(
            status="healthy" if healthy else "unhealthy",
            message=None if healthy else "Vault connection failed",
        )
    except Exception as e:
        checks["vault"] = HealthCheck(
            status="unhealthy",
            message=str(e),
        )

    # Check Cache
    try:
        cache = create_cache_service()
        await cache.set("health_check", "ok", ttl=1)
        value = await cache.get("health_check")
        healthy = value == "ok"
        checks["cache"] = HealthCheck(
            status="healthy" if healthy else "unhealthy",
            message=None if healthy else "Cache read/write failed",
        )
    except Exception as e:
        checks["cache"] = HealthCheck(
            status="unhealthy",
            message=str(e),
        )

    # Overall status
    all_healthy = all(c.status == "healthy" for c in checks.values())
    overall_status = "healthy" if all_healthy else "degraded" if any(c.status == "healthy" for c in checks.values()) else "unhealthy"

    return HealthResponse(
        status=overall_status,
        checks=checks,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/readiness")
async def readiness_check():
    """Readiness check endpoint."""
    # Similar to health but for K8s readiness probe
    if _admin_db and _token_db:
        admin_healthy = await _admin_db.health_check()
        token_healthy = await _token_db.health_check()

        if admin_healthy and token_healthy:
            return {"status": "ready"}

    return {"status": "not_ready"}, 503


@router.get("/liveness")
async def liveness_check():
    """Liveness check endpoint."""
    return {"status": "alive"}

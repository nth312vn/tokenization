"""API dependencies for FastAPI."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from uuid import UUID

from tokenization.db.connection import get_admin_db, get_token_db
from tokenization.models.admin import User
from tokenization.services.permission import get_permission_service


async def get_request_id(
    x_request_id: Annotated[str | None, Header(alias="X-Request-ID")] = None,
) -> UUID:
    """Get or generate request ID.

    Args:
        x_request_id: Request ID from header

    Returns:
        Request ID
    """
    from uuid import uuid4

    if x_request_id:
        try:
            return UUID(x_request_id)
        except ValueError:
            pass
    return uuid4()


async def get_trace_id(
    x_trace_id: Annotated[str | None, Header(alias="X-Trace-ID")] = None,
) -> UUID:
    """Get or generate trace ID.

    Args:
        x_trace_id: Trace ID from header

    Returns:
        Trace ID
    """
    from uuid import uuid4

    if x_trace_id:
        try:
            return UUID(x_trace_id)
        except ValueError:
            pass
    return uuid4()


async def get_client_ip(request: Request) -> str | None:
    """Get client IP address.

    Args:
        request: FastAPI request

    Returns:
        Client IP or None
    """
    # Check for forwarded IP
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()

    # Check for real IP
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip

    # Fall back to direct IP
    if request.client:
        return request.client.host

    return None


async def get_user_agent(request: Request) -> str | None:
    """Get user agent.

    Args:
        request: FastAPI request

    Returns:
        User agent or None
    """
    return request.headers.get("User-Agent")


async def get_current_user_id(
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> int:
    """Get current user ID from JWT or API key.

    Args:
        authorization: Authorization header
        x_api_key: API key header

    Returns:
        User ID

    Raises:
        HTTPException: If authentication fails
    """
    if not authorization and not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication",
        )

    # For now, return a mock user ID
    # In production, implement proper JWT/API key validation
    return 1


async def get_current_user(
    user_id: Annotated[int, Depends(get_current_user_id)],
) -> User:
    """Get current user.

    Args:
        user_id: User ID from dependency

    Returns:
        User

    Raises:
        HTTPException: If user not found
    """
    # TODO: Implement proper user lookup
    # For now, return a mock user
    return User(
        id=user_id,
        username="admin",
        email="admin@local",
        password_hash="",
        salt="",
    )


async def require_permission(
    user_id: Annotated[int, Depends(get_current_user_id)],
    permission_name: str,
    system_id: int | None = None,
    domain_id: int | None = None,
) -> None:
    """Dependency to require specific permission.

    Args:
        user_id: User ID
        permission_name: Permission name
        system_id: System ID (optional)
        domain_id: Domain ID (optional)

    Raises:
        HTTPException: If permission denied
    """
    from tokenization.db.connection import get_admin_db

    async with get_admin_db() as session:
        permission_service = get_permission_service()
        result = await permission_service.check_permission(
            session,
            user_id,
            permission_name,
            system_id=system_id,
            domain_id=domain_id,
        )

        if not result.granted:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "PERMISSION_DENIED",
                    "message": result.reason or "Permission denied",
                    "details": {
                        "required_permission": permission_name,
                        "system_id": system_id,
                        "domain_id": domain_id,
                    },
                },
            )


def require_admin_permission():
    """Require admin permission."""
    return Depends(require_permission)


def require_tokenize_permission():
    """Require tokenize permission."""
    return Depends(require_permission)


def require_detokenize_permission():
    """Require detokenize permission."""
    return Depends(require_permission)

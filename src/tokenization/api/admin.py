"""Admin API endpoints for system management."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from tokenization.api.deps import (
    get_client_ip,
    get_current_user_id,
    get_request_id,
    get_trace_id,
    get_user_agent,
)
from tokenization.db.connection import get_admin_db, get_token_db
from tokenization.exceptions import (
    PermissionDeniedError,
    SystemExistsError,
    DomainExistsError,
    SystemNotFoundError,
    DomainNotFoundError,
    ProvisioningError,
    SchemaCreateFailedError,
)
from tokenization.models.admin import System, Domain
from tokenization.models.schemas import (
    DomainCreate,
    SuccessResponse,
    SystemCreate,
)
from tokenization.services.audit import AuditEventType, get_audit_service
from tokenization.services.permission import get_permission_service
from tokenization.services.provisioning import get_provisioning_service

router = APIRouter(prefix="/v1/admin", tags=["Admin"])


# ============================================================================
# System Management
# ============================================================================

@router.post("/systems")
async def create_system(
    request: SystemCreate,
    user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """Create a new system.

    Creates a new system with its own schema for tokenization data.
    """
    # Check admin permission
    permission_service = get_permission_service()
    perm_result = await permission_service.check_permission(
        admin_session,
        user_id,
        "system.create",
    )

    if not perm_result.granted:
        raise PermissionDeniedError(
            message="Permission denied to create system",
            details={"required_permission": "system.create"},
        )

    # Check if slug already exists
    existing = await admin_session.execute(
        select(System).where(System.slug == request.slug)
    )
    if existing.scalar_one_or_none():
        raise SystemExistsError(
            message=f"System with slug '{request.slug}' already exists",
            details={"slug": request.slug},
        )

    # Create system in Admin DB
    system = System(
        name=request.name,
        slug=request.slug,
        description=request.description,
        schema_name=request.slug,
        status="active",
        created_by=user_id,
        metadata=request.metadata,
    )
    admin_session.add(system)
    await admin_session.flush()

    # Create schema in Tokenization DB
    async with get_token_db() as token_session:
        provisioning = get_provisioning_service()
        try:
            await provisioning.create_schema(token_session, system.schema_name)
        except Exception as e:
            await admin_session.rollback()
            raise SchemaCreateFailedError(
                message=f"Failed to create schema '{system.schema_name}'",
                details={"schema": system.schema_name, "error": str(e)},
            ) from e

    await admin_session.commit()

    # Log audit
    audit = get_audit_service()
    await audit.log_admin_action(
        user_id=user_id,
        action=AuditEventType.CREATE_SYSTEM.value,
        status="success",
        request_metadata={"system_id": system.id, "system_slug": system.slug},
    )

    return SuccessResponse(
        data={
            "id": system.id,
            "name": system.name,
            "slug": system.slug,
            "schema_name": system.schema_name,
            "description": system.description,
            "status": system.status,
            "created_at": system.created_at.isoformat(),
            "created_by": {"id": user_id},
        }
    )


@router.get("/systems")
async def list_systems(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    status: str | None = Query(None),
    search: str | None = Query(None),
    user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """List all systems."""
    query = select(System)

    if status:
        query = query.where(System.status == status)
    if search:
        query = query.where(
            (System.name.ilike(f"%{search}%")) | (System.slug.ilike(f"%{search}%"))
        )

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await admin_session.execute(count_query)
    total = total_result.scalar_one()

    # Paginate
    query = query.order_by(System.created_at.desc())
    query = query.limit(limit).offset((page - 1) * limit)

    result = await admin_session.execute(query)
    systems = result.scalars().all()

    return SuccessResponse(
        data={
            "systems": [
                {
                    "id": s.id,
                    "name": s.name,
                    "slug": s.slug,
                    "status": s.status,
                    "created_at": s.created_at.isoformat(),
                }
                for s in systems
            ],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": (total + limit - 1) // limit,
            },
        }
    )


@router.get("/systems/{system_id}")
async def get_system(
    system_id: int,
    user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """Get system details."""
    result = await admin_session.execute(select(System).where(System.id == system_id))
    system = result.scalar_one_or_none()

    if not system:
        raise SystemNotFoundError(
            message=f"System with id {system_id} not found",
            details={"system_id": system_id},
        )

    # Get domain count
    count_result = await admin_session.execute(
        select(func.count()).where(Domain.system_id == system_id)
    )
    domain_count = count_result.scalar_one()

    return SuccessResponse(
        data={
            "id": system.id,
            "name": system.name,
            "slug": system.slug,
            "schema_name": system.schema_name,
            "description": system.description,
            "status": system.status,
            "domain_count": domain_count,
            "created_at": system.created_at.isoformat(),
            "updated_at": system.updated_at.isoformat(),
        }
    )


# ============================================================================
# Domain Management
# ============================================================================

@router.post("/systems/{system_id}/domains")
async def create_domain(
    system_id: int,
    request: DomainCreate,
    user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """Create a new domain within a system."""
    # Check system exists
    system_result = await admin_session.execute(select(System).where(System.id == system_id))
    system = system_result.scalar_one_or_none()
    if not system:
        raise SystemNotFoundError(
            message=f"System with id {system_id} not found",
            details={"system_id": system_id},
        )

    # Check permission
    permission_service = get_permission_service()
    perm_result = await permission_service.check_permission(
        admin_session,
        user_id,
        "domain.create",
        system_id=system_id,
    )

    if not perm_result.granted:
        raise PermissionDeniedError(
            message="Permission denied to create domain",
            details={
                "system_id": system_id,
                "required_permission": "domain.create",
            },
        )

    # Check if domain already exists
    existing = await admin_session.execute(
        select(Domain).where(
            and_(
                Domain.system_id == system_id,
                Domain.slug == request.slug,
            )
        )
    )
    if existing.scalar_one_or_none():
        raise DomainExistsError(
            message=f"Domain '{request.slug}' already exists in this system",
            details={"system_id": system_id, "domain_slug": request.slug},
        )

    # Create domain
    domain = Domain(
        system_id=system_id,
        name=request.name,
        slug=request.slug,
        description=request.description,
        current_version=request.current_version,
        retention_days=request.retention_days,
        status="active",
        created_by=user_id,
        metadata=request.metadata,
    )
    admin_session.add(domain)
    await admin_session.commit()

    # Log audit
    audit = get_audit_service()
    await audit.log_admin_action(
        user_id=user_id,
        action=AuditEventType.CREATE_DOMAIN.value,
        status="success",
        request_metadata={"domain_id": domain.id, "domain_slug": domain.slug},
    )

    return SuccessResponse(
        data={
            "id": domain.id,
            "system_id": domain.system_id,
            "name": domain.name,
            "slug": domain.slug,
            "description": domain.description,
            "current_version": domain.current_version,
            "retention_days": domain.retention_days,
            "status": domain.status,
            "created_at": domain.created_at.isoformat(),
        }
    )


@router.get("/systems/{system_id}/domains")
async def list_domains(
    system_id: int,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """List domains in a system."""
    query = select(Domain).where(Domain.system_id == system_id)

    # Count
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await admin_session.execute(count_query)
    total = total_result.scalar_one()

    # Paginate
    query = query.order_by(Domain.created_at.desc())
    query = query.limit(limit).offset((page - 1) * limit)

    result = await admin_session.execute(query)
    domains = result.scalars().all()

    return SuccessResponse(
        data={
            "domains": [
                {
                    "id": d.id,
                    "system_id": d.system_id,
                    "name": d.name,
                    "slug": d.slug,
                    "description": d.description,
                    "current_version": d.current_version,
                    "status": d.status,
                    "created_at": d.created_at.isoformat(),
                }
                for d in domains
            ],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": (total + limit - 1) // limit,
            },
        }
    )


# ============================================================================
# Audit Logs
# ============================================================================

@router.get("/audit-logs")
async def get_audit_logs(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=1000),
    user_id: int | None = Query(None),
    system_id: int | None = Query(None),
    domain_id: int | None = Query(None),
    operation_type: str | None = Query(None),
    status: str | None = Query(None),
    auth_status: str | None = Query(None),
    from_date: datetime | None = Query(None),
    to_date: datetime | None = Query(None),
    current_user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """Query audit logs.

    Requires admin.audit permission.
    """
    # Check permission
    permission_service = get_permission_service()
    perm_result = await permission_service.check_permission(
        admin_session,
        current_user_id,
        "admin.audit",
    )

    if not perm_result.granted:
        raise PermissionDeniedError(
            message="Permission denied to view audit logs",
            details={"required_permission": "admin.audit"},
        )

    audit = get_audit_service()
    logs, total = await audit.query_logs(
        session=admin_session,
        user_id=user_id,
        system_id=system_id,
        domain_id=domain_id,
        operation_type=operation_type,
        status=status,
        auth_status=auth_status,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=(page - 1) * limit,
    )

    # Get summary
    summary = await audit.get_summary(
        session=admin_session,
        user_id=user_id,
        system_id=system_id,
        domain_id=domain_id,
        from_date=from_date,
        to_date=to_date,
    )

    return SuccessResponse(
        data={
            "logs": [
                {
                    "id": log.id,
                    "request_time": log.request_time.isoformat(),
                    "duration_ms": log.duration_ms,
                    "total_tokens": log.total_tokens,
                    "auth_status": log.auth_status,
                    "status": log.status,
                    "operation_type": log.operation_type,
                    "system": {"id": log.system.id, "name": log.system.name} if log.system else None,
                    "domain": {"id": log.domain.id, "name": log.domain.name} if log.domain else None,
                    "version": log.version,
                    "user": {"id": log.user.id, "username": log.user.username} if log.user else None,
                    "request_id": str(log.request_id) if log.request_id else None,
                    "trace_id": str(log.trace_id) if log.trace_id else None,
                    "ip_address": str(log.ip_address) if log.ip_address else None,
                    "error_message": log.error_message,
                }
                for log in logs
            ],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": (total + limit - 1) // limit,
            },
            "summary": summary,
        }
    )


# ============================================================================
# Configuration
# ============================================================================

@router.get("/config")
async def get_config(
    user_id: Annotated[int, Depends(get_current_user_id)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
) -> SuccessResponse:
    """Get system configuration.

    Requires admin.config permission.
    """
    permission_service = get_permission_service()
    perm_result = await permission_service.check_permission(
        admin_session,
        user_id,
        "admin.config",
    )

    if not perm_result.granted:
        raise PermissionDeniedError(
            message="Permission denied to view configuration",
            details={"required_permission": "admin.config"},
        )

    from tokenization.core.config import get_settings

    settings = get_settings()

    return SuccessResponse(
        data={
            "vault": {
                "transit_engine": settings.vault_transit_path,
                "key_name": settings.vault_key_name,
            },
            "token": {
                "length": settings.token_length,
                "prefix": settings.token_prefix,
            },
            "audit": {
                "retention_days": settings.audit_retention_days,
                "enabled": settings.audit_enabled,
            },
            "provisioning": {
                "enabled": settings.provisioning_enabled,
            },
        }
    )


@router.post("/config/rotate-key")
async def rotate_key(
    new_key_name: str | None = Query(None, description="New key name"),
    migrate_existing: bool = Query(False, description="Migrate existing data"),
    batch_size: int = Query(1000, description="Batch size for migration"),
    user_id: Annotated[int, Depends(get_current_user_id)],
) -> SuccessResponse:
    """Rotate encryption keys.

    Requires admin.key_rotate permission.
    """
    # TODO: Implement key rotation with migration
    return SuccessResponse(
        data={
            "rotation_id": "rot_mock",
            "status": "pending",
            "message": "Key rotation not yet implemented",
        }
    )

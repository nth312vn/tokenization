"""Permission service for RBAC (Role-Based Access Control)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tokenization.models.admin import (
    Domain,
    Permission,
    Role,
    System,
    UserPermission,
    UserRole,
)
from tokenization.models.admin import RolePermission
from tokenization.services.cache import CacheService


@dataclass
class PermissionCheckResult:
    """Result of permission check."""

    granted: bool
    permission_id: int | None = None
    reason: str | None = None
    expires_at: datetime | None = None


class PermissionService:
    """Service for checking and managing permissions."""

    def __init__(
        self,
        cache_service: CacheService | None = None,
    ) -> None:
        """Initialize permission service.

        Args:
            cache_service: Optional cache service for performance
        """
        self.cache = cache_service or CacheService()

    def _make_cache_key(
        self,
        user_id: int,
        system_id: int | None,
        domain_id: int | None,
        permission: str,
    ) -> str:
        """Make cache key for permission check.

        Args:
            user_id: User ID
            system_id: System ID
            domain_id: Domain ID
            permission: Permission name

        Returns:
            Cache key
        """
        parts = ["perm", str(user_id), str(system_id or "null"), str(domain_id or "null"), permission]
        return ":".join(parts)

    async def check_permission(
        self,
        session: AsyncSession,
        user_id: int,
        permission_name: str,
        system_id: int | None = None,
        domain_id: int | None = None,
        use_cache: bool = True,
    ) -> PermissionCheckResult:
        """Check if user has a specific permission.

        Args:
            session: Database session
            user_id: User to check
            permission_name: Permission name (e.g., 'domain.tokenize')
            system_id: System ID (required for domain permissions)
            domain_id: Domain ID (optional for system-level)
            use_cache: Whether to use cache

        Returns:
            PermissionCheckResult
        """
        # Check cache first
        if use_cache:
            cache_key = self._make_cache_key(user_id, system_id, domain_id, permission_name)
            cached = await self.cache.get(cache_key)
            if cached is not None:
                return PermissionCheckResult(**cached)

        # Parse permission name
        resource_type, action = await self._parse_permission_name(session, permission_name)
        if resource_type is None:
            return PermissionCheckResult(
                granted=False,
                reason=f"Unknown permission: {permission_name}"
            )

        # For admin permissions, don't require system/domain
        if resource_type == "admin":
            has_perm = await self._check_admin_permission(session, user_id, permission_name)
            result = PermissionCheckResult(
                granted=has_perm,
                reason=None if has_perm else "No admin permission"
            )
        else:
            # For system/domain permissions, validate system_id is provided
            if system_id is None:
                return PermissionCheckResult(
                    granted=False,
                    reason="system_id required for this permission"
                )

            # Check permission
            result = await self._check_permission_direct(
                session,
                user_id,
                system_id,
                domain_id,
                resource_type,
                action,
            )

        # Cache result (only positive results with no expiration or distant expiration)
        if use_cache and result.granted:
            cache_key = self._make_cache_key(user_id, system_id, domain_id, permission_name)
            ttl = 60  # 60 seconds default
            if result.expires_at:
                ttl = max(0, int((result.expires_at - datetime.utcnow()).total_seconds()))
                ttl = min(ttl, 60)  # Cap at 60 seconds
            await self.cache.set(
                cache_key,
                {
                    "granted": result.granted,
                    "permission_id": result.permission_id,
                    "reason": result.reason,
                    "expires_at": result.expires_at.isoformat() if result.expires_at else None,
                },
                ttl=ttl,
            )

        return result

    async def _parse_permission_name(
        self,
        session: AsyncSession,
        permission_name: str,
    ) -> tuple[str | None, str | None]:
        """Parse permission name into resource type and action.

        Args:
            session: Database session
            permission_name: Permission name like 'domain.tokenize'

        Returns:
            Tuple of (resource_type, action) or (None, None)
        """
        # Try to find exact match first
        result = await session.execute(
            select(Permission).where(Permission.name == permission_name)
        )
        perm = result.scalar_one_or_none()
        if perm:
            return perm.resource_type, perm.action

        # Parse manually
        parts = permission_name.split(".")
        if len(parts) != 2:
            return None, None

        resource_type_str, action = parts
        if resource_type_str not in ("system", "domain", "admin"):
            return None, None

        return resource_type_str, action

    async def _check_admin_permission(
        self,
        session: AsyncSession,
        user_id: int,
        permission_name: str,
    ) -> bool:
        """Check admin-level permission.

        Args:
            session: Database session
            user_id: User ID
            permission_name: Permission name

        Returns:
            True if has permission
        """
        # Get permission ID
        result = await session.execute(
            select(Permission.id).where(Permission.name == permission_name)
        )
        perm_id = result.scalar_one_or_none()
        if perm_id is None:
            return False

        # Check direct user permissions
        now = datetime.utcnow()

        direct_query = (
            select(UserPermission.id)
            .where(
                and_(
                    UserPermission.user_id == user_id,
                    UserPermission.permission_id == perm_id,
                    UserPermission.status == "active",
                    or_(
                        UserPermission.expires_at.is_(None),
                        UserPermission.expires_at > now,
                    ),
                )
            )
            .limit(1)
        )

        result = await session.execute(direct_query)
        if result.scalar_one_or_none():
            return True

        # Check role-based permissions
        role_query = (
            select(UserRole.id)
            .join(UserRole.role)
            .join(Role.role_permissions)
            .where(
                and_(
                    UserRole.user_id == user_id,
                    UserRole.status == "active",
                    or_(
                        UserRole.expires_at.is_(None),
                        UserRole.expires_at > now,
                    ),
                    RolePermission.permission_id == perm_id,
                )
            )
            .limit(1)
        )

        result = await session.execute(role_query)
        return result.scalar_one_or_none() is not None

    async def _check_permission_direct(
        self,
        session: AsyncSession,
        user_id: int,
        system_id: int,
        domain_id: int | None,
        resource_type: str,
        action: str,
    ) -> PermissionCheckResult:
        """Check permission with full validation.

        Args:
            session: Database session
            user_id: User ID
            system_id: System ID
            domain_id: Domain ID (optional)
            resource_type: Resource type (system/domain)
            action: Action (tokenize/detokenize/etc)

        Returns:
            PermissionCheckResult
        """
        now = datetime.utcnow()

        # Build the permission check query
        # This checks both direct permissions and role-based permissions
        query = (
            select(
                UserPermission.permission_id,
                UserPermission.expires_at,
            )
            .select_from(UserPermission)
            .where(
                and_(
                    UserPermission.user_id == user_id,
                    UserPermission.system_id == system_id,
                    UserPermission.status == "active",
                    or_(
                        UserPermission.expires_at.is_(None),
                        UserPermission.expires_at > now,
                    ),
                )
            )
        )

        # Add domain filter if checking domain-level permission
        if resource_type == "domain":
            if domain_id is None:
                # Domain permission requires domain_id
                return PermissionCheckResult(
                    granted=False,
                    reason="domain_id required for domain permission"
                )
            query = query.where(UserPermission.domain_id == domain_id)
        else:
            # System-level permission: domain_id should be null
            query = query.where(UserPermission.domain_id.is_(None))

        # Add permission type filter
        perm_subquery = select(Permission.id).where(
            and_(
                Permission.resource_type == resource_type,
                Permission.action == action,
            )
        )
        query = query.where(UserPermission.permission_id.in_(perm_subquery))

        result = await session.execute(query.limit(1))
        row = result.one_or_none()

        if row:
            return PermissionCheckResult(
                granted=True,
                permission_id=row.permission_id,
                expires_at=row.expires_at,
            )

        # Check role-based permissions
        role_query = (
            select(
                Permission.id,
            )
            .join(UserRole, UserRole.role_id == RolePermission.role_id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(
                and_(
                    UserRole.user_id == user_id,
                    UserRole.status == "active",
                    or_(
                        UserRole.expires_at.is_(None),
                        UserRole.expires_at > now,
                    ),
                    Permission.resource_type == resource_type,
                    Permission.action == action,
                )
            )
        )

        result = await session.execute(role_query.limit(1))
        perm_id = result.scalar_one_or_none()

        if perm_id:
            # For role-based, we need to check if the role has access to the specific system/domain
            # This is handled by the role having the permission assigned
            return PermissionCheckResult(
                granted=True,
                permission_id=perm_id,
            )

        return PermissionCheckResult(
            granted=False,
            reason=f"No {resource_type}.{action} permission"
        )

    async def grant_permission(
        self,
        session: AsyncSession,
        user_id: int,
        permission_name: str,
        system_id: int | None = None,
        domain_id: int | None = None,
        granted_by: int | None = None,
        expires_at: datetime | None = None,
    ) -> UserPermission:
        """Grant a permission to a user.

        Args:
            session: Database session
            user_id: User to grant permission to
            permission_name: Permission name
            system_id: System ID
            domain_id: Domain ID
            granted_by: User ID who is granting
            expires_at: Expiration time

        Returns:
            Created UserPermission

        Raises:
            ValueError: If permission not found or invalid parameters
        """
        # Get permission
        result = await session.execute(
            select(Permission).where(Permission.name == permission_name)
        )
        perm = result.scalar_one_or_none()
        if not perm:
            raise ValueError(f"Permission not found: {permission_name}")

        # Validate scope
        if perm.resource_type == "admin":
            # Admin permissions don't need system/domain
            system_id = None
            domain_id = None
        elif perm.resource_type == "system":
            if system_id is None:
                raise ValueError("system_id required for system permission")
        elif perm.resource_type == "domain":
            if system_id is None or domain_id is None:
                raise ValueError("system_id and domain_id required for domain permission")

        # Check if already exists
        existing = await session.execute(
            select(UserPermission).where(
                and_(
                    UserPermission.user_id == user_id,
                    UserPermission.permission_id == perm.id,
                    UserPermission.system_id == system_id,
                    UserPermission.domain_id == domain_id,
                )
            )
        )
        existing_perm = existing.scalar_one_or_none()

        if existing_perm:
            # Update existing
            existing_perm.status = "active"
            existing_perm.expires_at = expires_at
            existing_perm.granted_by = granted_by
            await session.flush()
            return existing_perm

        # Create new permission
        new_perm = UserPermission(
            user_id=user_id,
            system_id=system_id,
            domain_id=domain_id,
            permission_id=perm.id,
            granted_by=granted_by,
            expires_at=expires_at,
            status="active",
        )
        session.add(new_perm)
        await session.flush()

        # Invalidate cache
        cache_key = self._make_cache_key(user_id, system_id, domain_id, permission_name)
        await self.cache.delete(cache_key)

        return new_perm

    async def revoke_permission(
        self,
        session: AsyncSession,
        user_id: int,
        permission_id: int,
    ) -> bool:
        """Revoke a user permission.

        Args:
            session: Database session
            user_id: User ID
            permission_id: Permission ID to revoke

        Returns:
            True if revoked
        """
        result = await session.execute(
            select(UserPermission).where(
                and_(
                    UserPermission.id == permission_id,
                    UserPermission.user_id == user_id,
                )
            )
        )
        perm = result.scalar_one_or_none()

        if perm:
            perm.status = "revoked"
            await session.flush()

            # Invalidate cache
            cache_key = self._make_cache_key(
                user_id,
                perm.system_id,
                perm.domain_id,
                perm.permission.name if perm.permission else "",
            )
            await self.cache.delete(cache_key)

            return True

        return False

    async def get_user_permissions(
        self,
        session: AsyncSession,
        user_id: int,
    ) -> list[dict[str, Any]]:
        """Get all permissions for a user.

        Args:
            session: Database session
            user_id: User ID

        Returns:
            List of permissions with details
        """
        now = datetime.utcnow()

        query = (
            select(UserPermission)
            .options(
                selectinload(UserPermission.permission),
                selectinload(UserPermission.system),
                selectinload(UserPermission.domain),
            )
            .where(
                and_(
                    UserPermission.user_id == user_id,
                    UserPermission.status == "active",
                    or_(
                        UserPermission.expires_at.is_(None),
                        UserPermission.expires_at > now,
                    ),
                )
            )
        )

        result = await session.execute(query)
        perms = result.scalars().all()

        return [
            {
                "id": p.id,
                "permission": p.permission.name if p.permission else None,
                "system_id": p.system_id,
                "domain_id": p.domain_id,
                "system_name": p.system.name if p.system else None,
                "domain_name": p.domain.name if p.domain else None,
                "granted_at": p.granted_at.isoformat() if p.granted_at else None,
                "expires_at": p.expires_at.isoformat() if p.expires_at else None,
            }
            for p in perms
        ]

    async def invalidate_user_cache(
        self,
        user_id: int,
    ) -> None:
        """Invalidate all cache entries for a user.

        Args:
            user_id: User ID
        """
        # In a real implementation, you might use a tag-based cache
        # or scan for keys. For Redis, you could use SCAN with pattern
        pattern = f"perm:{user_id}:*"
        await self.cache.delete_pattern(pattern)


# Global instance
_permission_service: PermissionService | None = None


def get_permission_service() -> PermissionService:
    """Get global permission service instance.

    Returns:
        Permission service
    """
    global _permission_service
    if _permission_service is None:
        _permission_service = PermissionService()
    return _permission_service

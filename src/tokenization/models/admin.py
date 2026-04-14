"""Admin database models."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Mapped, mapped_column, relationship

from tokenization.models.base import Base, TimestampMixin

# Enums
UserStatus = Enum("active", "inactive", "locked", "deleted", name="user_status")
PermissionStatus = Enum("active", "expired", "revoked", name="permission_status")
OperationType = Enum(
    "tokenize",
    "detokenize",
    "create_system",
    "create_domain",
    "create_user",
    "set_permission",
    "rotate_key",
    "create_schema",
    "create_table",
    "admin_action",
    name="operation_type",
)
AuthStatus = Enum("allowed", "denied", name="auth_status")
RequestStatus = Enum("success", "failed", "partial", name="request_status")
SystemStatus = Enum("active", "inactive", "archived", name="system_status")
DomainStatus = Enum("active", "inactive", "archived", name="domain_status")
ResourceType = Enum("system", "domain", "admin", name="resource_type")
PermissionAction = Enum(
    "tokenize",
    "detokenize",
    "create",
    "read",
    "update",
    "delete",
    "admin",
    name="permission_action",
)


class User(Base, TimestampMixin):
    """User model."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    salt: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        UserStatus, default="active", nullable=False
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    # Relationships
    user_roles: Mapped[list["UserRole"]] = relationship(
        "UserRole", back_populates="user", cascade="all, delete-orphan"
    )
    user_permissions: Mapped[list["UserPermission"]] = relationship(
        "UserPermission", back_populates="user", cascade="all, delete-orphan"
    )
    api_keys: Mapped[list["ApiKey"]] = relationship(
        "ApiKey", back_populates="user", cascade="all, delete-orphan"
    )
    created_systems: Mapped[list["System"]] = relationship(
        "System", foreign_keys="System.created_by", back_populates="creator"
    )
    created_domains: Mapped[list["Domain"]] = relationship(
        "Domain", foreign_keys="Domain.created_by", back_populates="creator"
    )

    __table_args__ = (
        Index("idx_users_username", "username"),
        Index("idx_users_email", "email"),
        Index("idx_users_status", "status"),
    )


class Role(Base, TimestampMixin):
    """Role model."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_system_role: Mapped[bool] = mapped_column(Boolean, default=False)

    # Relationships
    role_permissions: Mapped[list["RolePermission"]] = relationship(
        "RolePermission", back_populates="role", cascade="all, delete-orphan"
    )
    user_roles: Mapped[list["UserRole"]] = relationship(
        "UserRole", back_populates="role", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("idx_roles_name", "name"),)


class Permission(Base):
    """Permission model."""

    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(ResourceType, nullable=False)
    action: Mapped[str] = mapped_column(PermissionAction, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )

    # Relationships
    role_permissions: Mapped[list["RolePermission"]] = relationship(
        "RolePermission", back_populates="permission", cascade="all, delete-orphan"
    )
    user_permissions: Mapped[list["UserPermission"]] = relationship(
        "UserPermission", back_populates="permission"
    )

    __table_args__ = (
        UniqueConstraint("resource_type", "action", name="uq_permissions_resource_action"),
        Index("idx_permissions_resource_action", "resource_type", "action"),
    )


class RolePermission(Base):
    """Role-Permission junction table."""

    __tablename__ = "role_permissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    permission_id: Mapped[int] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )

    # Relationships
    role: Mapped["Role"] = relationship("Role", back_populates="role_permissions")
    permission: Mapped["Permission"] = relationship("Permission", back_populates="role_permissions")

    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_role_permissions"),
        Index("idx_role_permissions_role", "role_id"),
    )


class UserRole(Base):
    """User-Role junction table."""

    __tablename__ = "user_roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(PermissionStatus, default="active")

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="user_roles", foreign_keys=[user_id])
    role: Mapped["Role"] = relationship("Role", back_populates="user_roles")
    grantor: Mapped["User | None"] = relationship("User", foreign_keys=[granted_by])

    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_user_roles"),
        Index("idx_user_roles_user", "user_id"),
        Index("idx_user_roles_role", "role_id"),
        Index("idx_user_roles_status", "status"),
    )


class System(Base, TimestampMixin):
    """System model."""

    __tablename__ = "systems"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    schema_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(SystemStatus, default="active")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    # Relationships
    creator: Mapped["User | None"] = relationship("User", back_populates="created_systems", foreign_keys=[created_by])
    domains: Mapped[list["Domain"]] = relationship(
        "Domain", back_populates="system", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_systems_name", "name"),
        Index("idx_systems_slug", "slug"),
        Index("idx_systems_schema", "schema_name"),
        Index("idx_systems_status", "status"),
    )


class Domain(Base, TimestampMixin):
    """Domain model."""

    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(
        ForeignKey("systems.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_version: Mapped[str] = mapped_column(String(50), default="v1")
    retention_days: Mapped[int] = mapped_column(Integer, default=2555)
    status: Mapped[str] = mapped_column(DomainStatus, default="active")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    # Relationships
    system: Mapped["System"] = relationship("System", back_populates="domains")
    creator: Mapped["User | None"] = relationship("User", back_populates="created_domains", foreign_keys=[created_by])
    versions: Mapped[list["DomainVersion"]] = relationship(
        "DomainVersion", back_populates="domain", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("system_id", "name", name="uq_domains_system_name"),
        UniqueConstraint("system_id", "slug", name="uq_domains_system_slug"),
        Index("idx_domains_system", "system_id"),
        Index("idx_domains_name", "name"),
        Index("idx_domains_status", "status"),
        Index("idx_domains_system_slug", "system_id", "slug"),
    )


class DomainVersion(Base):
    """Domain version model."""

    __tablename__ = "domain_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    domain_id: Mapped[int] = mapped_column(
        ForeignKey("domains.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    table_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("active", "deprecated", "archived", name="version_status"),
        default="active",
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    # Relationships
    domain: Mapped["Domain"] = relationship("Domain", back_populates="versions")

    __table_args__ = (
        UniqueConstraint("domain_id", "version", name="uq_domain_versions"),
        Index("idx_domain_versions_domain", "domain_id"),
        Index("idx_domain_versions_table", "table_name"),
    )


class UserPermission(Base):
    """Direct user permission model."""

    __tablename__ = "user_permissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    system_id: Mapped[int | None] = mapped_column(ForeignKey("systems.id"), nullable=True)
    domain_id: Mapped[int | None] = mapped_column(ForeignKey("domains.id"), nullable=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("permissions.id"), nullable=False)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(PermissionStatus, default="active")

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="user_permissions", foreign_keys=[user_id])
    system: Mapped["System | None"] = relationship("System")
    domain: Mapped["Domain | None"] = relationship("Domain")
    permission: Mapped["Permission"] = relationship("Permission", back_populates="user_permissions")
    grantor: Mapped["User | None"] = relationship("User", foreign_keys=[granted_by])

    __table_args__ = (
        CheckConstraint(
            "(system_id IS NOT NULL OR domain_id IS NOT NULL)",
            name="ck_user_permissions_scope",
        ),
        Index("idx_user_permissions_user", "user_id"),
        Index("idx_user_permissions_system", "system_id"),
        Index("idx_user_permissions_domain", "domain_id"),
        Index("idx_user_permissions_permission", "permission_id"),
        Index("idx_user_permissions_status", "status"),
        Index(
            "idx_user_permissions_active",
            "user_id",
            "system_id",
            "domain_id",
            "permission_id",
            postgresql_where="status = 'active' AND (expires_at IS NULL OR expires_at > NOW())",
        ),
    )


class AuditLog(Base):
    """Audit log model."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    auth_status: Mapped[str] = mapped_column(AuthStatus, nullable=False)
    status: Mapped[str] = mapped_column(RequestStatus, nullable=False)
    operation_type: Mapped[str] = mapped_column(OperationType, nullable=False)
    system_id: Mapped[int | None] = mapped_column(ForeignKey("systems.id"), nullable=True)
    domain_id: Mapped[int | None] = mapped_column(ForeignKey("domains.id"), nullable=True)
    version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    request_id: Mapped[UUID | None] = mapped_column(nullable=True)
    request_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    response_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    trace_id: Mapped[UUID | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )

    # Relationships
    system: Mapped["System | None"] = relationship("System")
    domain: Mapped["Domain | None"] = relationship("Domain")
    user: Mapped["User | None"] = relationship("User")

    __table_args__ = (
        Index("idx_audit_logs_user", "user_id"),
        Index("idx_audit_logs_system", "system_id"),
        Index("idx_audit_logs_domain", "domain_id"),
        Index("idx_audit_logs_operation_type", "operation_type"),
        Index("idx_audit_logs_request_time", "request_time"),
        Index("idx_audit_logs_auth_status", "auth_status"),
        Index("idx_audit_logs_status", "status"),
        Index("idx_audit_logs_trace_id", "trace_id"),
        Index("idx_audit_logs_dashboard", "system_id", "domain_id", "request_time"),
    )


class SystemConfig(Base):
    """System configuration model."""

    __tablename__ = "system_configurations"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow
    )


class ApiKey(Base):
    """API Key model."""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        Enum("active", "revoked", "expired", name="api_key_status"),
        default="active",
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="api_keys")
    creator: Mapped["User | None"] = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_api_keys_user", "user_id"),
        Index("idx_api_keys_hash", "key_hash"),
        Index("idx_api_keys_prefix", "key_prefix"),
        Index("idx_api_keys_status", "status"),
    )

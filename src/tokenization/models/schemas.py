"""Pydantic schemas for API requests and responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from tokenization.models.base import Base


# ============================================================================
# Common Schemas
# ============================================================================

class Meta(BaseModel):
    """Response metadata."""

    request_id: str | None = None
    trace_id: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ErrorDetail(BaseModel):
    """Error detail."""

    code: str
    message: str
    details: dict[str, Any] | None = None


class SuccessResponse(BaseModel):
    """Success response wrapper."""

    success: bool = True
    data: Any
    meta: Meta = Field(default_factory=Meta)


class ErrorResponse(BaseModel):
    """Error response wrapper."""

    success: bool = False
    error: ErrorDetail
    meta: Meta = Field(default_factory=Meta)


# ============================================================================
# Tokenize Schemas
# ============================================================================

class TokenizeItemMetadata(BaseModel):
    """Metadata for a tokenize item."""

    card_type: str | None = None
    expiry: str | None = None
    issuer: str | None = None
    data_type: str | None = None
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class TokenizeItem(BaseModel):
    """Single item to tokenize."""

    field: str = Field(..., description="Field name for the data")
    value: str = Field(..., description="Value to tokenize", min_length=1)
    metadata: TokenizeItemMetadata = Field(
        default_factory=TokenizeItemMetadata,
        description="Optional metadata to store with the token"
    )


class TokenizeOptions(BaseModel):
    """Tokenize options."""

    ttl: int | None = Field(None, description="Time to live in seconds", ge=0)
    preserve_format: bool = Field(False, description="Preserve format of original value")


class TokenizeRequest(BaseModel):
    """Tokenize request."""

    system: str = Field(..., description="System identifier", min_length=1)
    domain: str = Field(..., description="Domain identifier", min_length=1)
    version: str = Field(default="v1", description="Domain version", pattern=r"^v\d+(_\d+)?$")
    data: list[TokenizeItem] = Field(..., description="Data items to tokenize", min_length=1)
    options: TokenizeOptions = Field(default_factory=TokenizeOptions)


class TokenizeResultItem(BaseModel):
    """Single tokenize result."""

    field: str
    token: str
    checksum: str
    metadata: TokenizeItemMetadata


class TokenizeSummary(BaseModel):
    """Tokenize summary."""

    total: int
    successful: int
    failed: int


class TokenizeResponse(BaseModel):
    """Tokenize response."""

    system: str
    domain: str
    version: str
    results: list[TokenizeResultItem]
    summary: TokenizeSummary


# ============================================================================
# Batch Tokenize Schemas
# ============================================================================

class BatchTokenizeRecord(BaseModel):
    """Single record in batch tokenize."""

    record_id: str = Field(..., description="Unique identifier for this record")
    data: list[TokenizeItem] = Field(..., description="Data items to tokenize")


class BatchTokenizeOptions(BaseModel):
    """Batch tokenize options."""

    async: bool = Field(False, description="Process asynchronously")


class BatchTokenizeRequest(BaseModel):
    """Batch tokenize request."""

    system: str = Field(..., description="System identifier", min_length=1)
    domain: str = Field(..., description="Domain identifier", min_length=1)
    version: str = Field(default="v1", description="Domain version")
    batch: list[BatchTokenizeRecord] = Field(..., description="Batch of records", min_length=1)
    options: BatchTokenizeOptions = Field(default_factory=BatchTokenizeOptions)


class BatchTokenizeResultItem(BaseModel):
    """Result item for a record."""

    record_id: str
    status: str
    data: list[TokenizeResultItem] | None = None
    error: str | None = None


class BatchTokenizeSummary(BaseModel):
    """Batch tokenize summary."""

    batch_id: str
    total_records: int
    successful: int
    failed: int
    total_tokens: int


class BatchTokenizeResponse(BaseModel):
    """Batch tokenize response."""

    system: str
    domain: str
    version: str
    batch_id: str
    results: list[BatchTokenizeResultItem]
    summary: BatchTokenizeSummary


# ============================================================================
# Detokenize Schemas
# ============================================================================

class DetokenizeItem(BaseModel):
    """Single item to detokenize."""

    field: str = Field(..., description="Field name")
    token: str = Field(..., description="Token to detokenize", min_length=1)


class DetokenizeRequest(BaseModel):
    """Detokenize request."""

    system: str = Field(..., description="System identifier", min_length=1)
    domain: str = Field(..., description="Domain identifier", min_length=1)
    version: str = Field(default="v1", description="Domain version")
    tokens: list[DetokenizeItem] = Field(..., description="Tokens to detokenize", min_length=1)


class DetokenizeResultItem(BaseModel):
    """Single detokenize result."""

    field: str
    token: str
    value: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class NotFoundItem(BaseModel):
    """Not found item."""

    field: str
    token: str


class DetokenizeSummary(BaseModel):
    """Detokenize summary."""

    total: int
    successful: int
    failed: int
    not_found: list[NotFoundItem]


class DetokenizeResponse(BaseModel):
    """Detokenize response."""

    system: str
    domain: str
    version: str
    results: list[DetokenizeResultItem]
    summary: DetokenizeSummary


# ============================================================================
# Batch Detokenize Schemas
# ============================================================================

class BatchDetokenizeRecord(BaseModel):
    """Single record in batch detokenize."""

    record_id: str = Field(..., description="Unique identifier for this record")
    tokens: list[DetokenizeItem] = Field(..., description="Tokens to detokenize")


class BatchDetokenizeRequest(BaseModel):
    """Batch detokenize request."""

    system: str = Field(..., description="System identifier", min_length=1)
    domain: str = Field(..., description="Domain identifier", min_length=1)
    version: str = Field(default="v1", description="Domain version")
    batch: list[BatchDetokenizeRecord] = Field(..., description="Batch of records", min_length=1)


class BatchDetokenizeResultItem(BaseModel):
    """Result item for a record."""

    record_id: str
    status: str
    data: list[DetokenizeResultItem] | None = None
    error: str | None = None


class BatchDetokenizeResponse(BaseModel):
    """Batch detokenize response."""

    system: str
    domain: str
    version: str
    results: list[BatchDetokenizeResultItem]
    summary: DetokenizeSummary


# ============================================================================
# Admin Schemas
# ============================================================================

class SystemCreate(BaseModel):
    """Create system request."""

    name: str = Field(..., description="System name", min_length=1, max_length=100)
    slug: str = Field(..., description="System slug (alphanumeric, underscore, hyphen)", pattern=r"^[a-zA-Z0-9_-]+$")
    description: str | None = Field(None, description="System description")
    metadata: dict[str, Any] = Field(default_factory=dict)


class SystemResponse(BaseModel):
    """System response."""

    id: int
    name: str
    slug: str
    schema_name: str
    description: str | None
    status: str
    created_at: datetime
    created_by: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DomainCreate(BaseModel):
    """Create domain request."""

    name: str = Field(..., description="Domain name", min_length=1, max_length=100)
    slug: str = Field(..., description="Domain slug", pattern=r"^[a-zA-Z0-9_-]+$")
    description: str | None = Field(None, description="Domain description")
    current_version: str = Field(default="v1", description="Current version")
    retention_days: int = Field(default=2555, description="Retention days", ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DomainResponse(BaseModel):
    """Domain response."""

    id: int
    system_id: int
    name: str
    slug: str
    description: str | None
    current_version: str
    retention_days: int
    status: str
    created_at: datetime
    created_by: dict[str, Any] | None = None
    metadata: dict[str, Any]


class DomainVersionCreate(BaseModel):
    """Create domain version request."""

    version: str = Field(..., description="Version string", pattern=r"^v\d+(_\d+)?$")
    description: str | None = Field(None, description="Version description")
    clone_from: str | None = Field(None, description="Clone from version")


class UserCreate(BaseModel):
    """Create user request."""

    username: str = Field(..., description="Username", min_length=3, max_length=50)
    email: str = Field(..., description="Email")
    password: str = Field(..., description="Password", min_length=8)
    roles: list[str] = Field(default_factory=list, description="Role names to assign")
    metadata: dict[str, Any] = Field(default_factory=dict)


class UserResponse(BaseModel):
    """User response."""

    id: int
    username: str
    email: str
    status: str
    roles: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    last_login_at: datetime | None = None


class PermissionGrant(BaseModel):
    """Permission grant request."""

    system_id: int | None = Field(None, description="System ID (null for admin permissions)")
    domain_id: int | None = Field(None, description="Domain ID (null for system-level)")
    permission: str = Field(..., description="Permission name")


class PermissionGrantRequest(BaseModel):
    """Grant permissions request."""

    permissions: list[PermissionGrant] = Field(..., description="Permissions to grant", min_length=1)
    expires_at: datetime | None = Field(None, description="Expiration time")


class PermissionResponse(BaseModel):
    """Permission response."""

    id: int
    user_id: int
    system_id: int | None
    domain_id: int | None
    permission: str
    granted_at: datetime
    expires_at: datetime | None


class PermissionListResponse(BaseModel):
    """Permission list response."""

    granted_permissions: list[PermissionResponse]


# ============================================================================
# Audit Log Schemas
# ============================================================================

class AuditLogFilter(BaseModel):
    """Audit log filter."""

    user_id: int | None = None
    system_id: int | None = None
    domain_id: int | None = None
    operation_type: str | None = None
    status: str | None = None
    auth_status: str | None = None
    from_date: datetime | None = None
    to_date: datetime | None = None


class AuditLogItem(BaseModel):
    """Audit log item."""

    id: int
    request_time: datetime
    duration_ms: int | None
    total_tokens: int
    auth_status: str
    status: str
    operation_type: str
    system: dict[str, Any] | None = None
    domain: dict[str, Any] | None = None
    version: str | None = None
    user: dict[str, Any] | None = None
    request_id: str | None = None
    trace_id: str | None = None
    ip_address: str | None = None
    error_message: str | None = None


class AuditLogSummary(BaseModel):
    """Audit log summary."""

    total_requests: int
    successful: int
    failed: int
    denied: int


class AuditLogResponse(BaseModel):
    """Audit log response."""

    logs: list[AuditLogItem]
    pagination: dict[str, Any]
    summary: AuditLogSummary


# ============================================================================
# Health Schemas
# ============================================================================

class HealthCheck(BaseModel):
    """Health check result."""

    status: str
    message: str | None = None


class HealthResponse(BaseModel):
    """Health response."""

    status: str
    version: str
    checks: dict[str, HealthCheck]
    timestamp: datetime


# ============================================================================
# Pagination
# ============================================================================

class PaginationParams(BaseModel):
    """Pagination parameters."""

    page: int = Field(default=1, ge=1)
    limit: int = Field(default=50, ge=1, le=1000)


class PaginatedResponse(BaseModel):
    """Paginated response."""

    page: int
    limit: int
    total: int
    total_pages: int

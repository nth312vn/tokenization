"""Common exception classes for tokenization system."""

from enum import Enum
from typing import Any

from pydantic import BaseModel


class ErrorCode(str, Enum):
    """Standard error codes."""

    # Authentication & Authorization
    UNAUTHORIZED = "UNAUTHORIZED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    API_KEY_INVALID = "API_KEY_INVALID"

    # Resource Not Found
    NOT_FOUND = "NOT_FOUND"
    USER_NOT_FOUND = "USER_NOT_FOUND"
    SYSTEM_NOT_FOUND = "SYSTEM_NOT_FOUND"
    DOMAIN_NOT_FOUND = "DOMAIN_NOT_FOUND"
    SCHEMA_NOT_FOUND = "SCHEMA_NOT_FOUND"
    TABLE_NOT_FOUND = "TABLE_NOT_FOUND"
    TOKEN_NOT_FOUND = "TOKEN_NOT_FOUND"
    PERMISSION_NOT_FOUND = "PERMISSION_NOT_FOUND"

    # Validation Errors
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_INPUT = "INVALID_INPUT"
    INVALID_VERSION_FORMAT = "INVALID_VERSION_FORMAT"
    INVALID_SYSTEM_SLUG = "INVALID_SYSTEM_SLUG"
    INVALID_DOMAIN_SLUG = "INVALID_DOMAIN_SLUG"

    # Conflict Errors
    CONFLICT = "CONFLICT"
    RESOURCE_EXISTS = "RESOURCE_EXISTS"
    SYSTEM_EXISTS = "SYSTEM_EXISTS"
    DOMAIN_EXISTS = "DOMAIN_EXISTS"
    USER_EXISTS = "USER_EXISTS"

    # Business Logic Errors
    TOKENIZATION_ERROR = "TOKENIZATION_ERROR"
    DETOKENIZATION_ERROR = "DETOKENIZATION_ERROR"
    ENCRYPTION_FAILED = "ENCRYPTION_FAILED"
    DECRYPTION_FAILED = "DECRYPTION_FAILED"

    # External Service Errors
    VAULT_ERROR = "VAULT_ERROR"
    VAULT_UNAVAILABLE = "VAULT_UNAVAILABLE"
    DATABASE_ERROR = "DATABASE_ERROR"
    CACHE_ERROR = "CACHE_ERROR"

    # Rate Limiting
    RATE_LIMITED = "RATE_LIMITED"

    # Server Errors
    INTERNAL_ERROR = "INTERNAL_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"

    # Provisioning
    PROVISIONING_ERROR = "PROVISIONING_ERROR"
    SCHEMA_CREATE_FAILED = "SCHEMA_CREATE_FAILED"
    TABLE_CREATE_FAILED = "TABLE_CREATE_FAILED"


class ErrorDetail(BaseModel):
    """Error detail model."""

    code: ErrorCode
    message: str
    details: dict[str, Any] | None = None
    field: str | None = None


class BaseAppException(Exception):
    """Base exception for application errors.

    All custom exceptions should inherit from this class.
    Provides consistent error structure with code, message, and details.
    """

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    message: str = "An internal error occurred"

    def __init__(
        self,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        field: str | None = None,
    ) -> None:
        """Initialize exception.

        Args:
            message: Error message (defaults to class message)
            details: Additional error details
            field: Field that caused the error (for validation errors)
        """
        self.message = message or self.message
        self.details = details or {}
        self.field = field
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """Convert exception to dictionary.

        Returns:
            Dictionary representation of error
        """
        result: dict[str, Any] = {
            "code": self.code.value,
            "message": self.message,
        }
        if self.details:
            result["details"] = self.details
        if self.field:
            result["field"] = self.field
        return result


# ============================================================================
# Authentication & Authorization Exceptions
# ============================================================================

class UnauthorizedError(BaseAppException):
    """User is not authenticated."""

    code = ErrorCode.UNAUTHORIZED
    http_status = 401
    message = "Authentication required"


class InvalidCredentialsError(UnauthorizedError):
    """Invalid credentials provided."""

    code = ErrorCode.INVALID_CREDENTIALS
    message = "Invalid username or password"


class TokenExpiredError(UnauthorizedError):
    """Authentication token has expired."""

    code = ErrorCode.TOKEN_EXPIRED
    message = "Authentication token has expired"


class ApiKeyInvalidError(UnauthorizedError):
    """API key is invalid or expired."""

    code = ErrorCode.API_KEY_INVALID
    message = "Invalid or expired API key"


class PermissionDeniedError(BaseAppException):
    """User does not have required permission."""

    code = ErrorCode.PERMISSION_DENIED
    http_status = 403
    message = "Permission denied"


# ============================================================================
# Resource Not Found Exceptions
# ============================================================================

class NotFoundError(BaseAppException):
    """Resource not found base class."""

    code = ErrorCode.NOT_FOUND
    http_status = 404
    message = "Resource not found"


class UserNotFoundError(NotFoundError):
    """User not found."""

    code = ErrorCode.USER_NOT_FOUND
    message = "User not found"


class SystemNotFoundError(NotFoundError):
    """System not found."""

    code = ErrorCode.SYSTEM_NOT_FOUND
    message = "System not found"


class DomainNotFoundError(NotFoundError):
    """Domain not found."""

    code = ErrorCode.DOMAIN_NOT_FOUND
    message = "Domain not found"


class SchemaNotFoundError(NotFoundError):
    """Schema not found."""

    code = ErrorCode.SCHEMA_NOT_FOUND
    message = "Database schema not found"


class TableNotFoundError(NotFoundError):
    """Table not found."""

    code = ErrorCode.TABLE_NOT_FOUND
    message = "Database table not found"


class TokenNotFoundError(NotFoundError):
    """Token not found."""

    code = ErrorCode.TOKEN_NOT_FOUND
    message = "Token not found or has been revoked"


# ============================================================================
# Validation Exceptions
# ============================================================================

class ValidationError(BaseAppException):
    """Input validation failed."""

    code = ErrorCode.VALIDATION_ERROR
    http_status = 400
    message = "Validation failed"


class InvalidInputError(ValidationError):
    """Invalid input value."""

    code = ErrorCode.INVALID_INPUT
    message = "Invalid input value"


class InvalidVersionFormatError(ValidationError):
    """Invalid version format."""

    code = ErrorCode.INVALID_VERSION_FORMAT
    message = "Invalid version format (expected: v1, v2_1, etc.)"


class InvalidSystemSlugError(ValidationError):
    """Invalid system slug format."""

    code = ErrorCode.INVALID_SYSTEM_SLUG
    message = "Invalid system slug (alphanumeric, underscore, hyphen only)"


class InvalidDomainSlugError(ValidationError):
    """Invalid domain slug format."""

    code = ErrorCode.INVALID_DOMAIN_SLUG
    message = "Invalid domain slug (alphanumeric, underscore, hyphen only)"


# ============================================================================
# Conflict Exceptions
# ============================================================================

class ConflictError(BaseAppException):
    """Resource conflict base class."""

    code = ErrorCode.CONFLICT
    http_status = 409
    message = "Resource conflict"


class ResourceExistsError(ConflictError):
    """Resource already exists."""

    code = ErrorCode.RESOURCE_EXISTS
    message = "Resource already exists"


class SystemExistsError(ResourceExistsError):
    """System already exists."""

    code = ErrorCode.SYSTEM_EXISTS
    message = "System with this slug already exists"


class DomainExistsError(ResourceExistsError):
    """Domain already exists."""

    code = ErrorCode.DOMAIN_EXISTS
    message = "Domain with this slug already exists"


class UserExistsError(ResourceExistsError):
    """User already exists."""

    code = ErrorCode.USER_EXISTS
    message = "User with this username or email already exists"


# ============================================================================
# Business Logic Exceptions
# ============================================================================

class TokenizationError(BaseAppException):
    """Tokenization operation failed."""

    code = ErrorCode.TOKENIZATION_ERROR
    http_status = 500
    message = "Tokenization operation failed"


class DetokenizationError(BaseAppException):
    """Detokenization operation failed."""

    code = ErrorCode.DETOKENIZATION_ERROR
    http_status = 500
    message = "Detokenization operation failed"


class EncryptionFailedError(TokenizationError):
    """Encryption failed."""

    code = ErrorCode.ENCRYPTION_FAILED
    message = "Failed to encrypt data"


class DecryptionFailedError(DetokenizationError):
    """Decryption failed."""

    code = ErrorCode.DECRYPTION_FAILED
    message = "Failed to decrypt data"


# ============================================================================
# External Service Exceptions
# ============================================================================

class VaultError(BaseAppException):
    """Vault/KMS operation failed."""

    code = ErrorCode.VAULT_ERROR
    http_status = 500
    message = "Vault operation failed"


class VaultUnavailableError(VaultError):
    """Vault is unavailable."""

    code = ErrorCode.VAULT_UNAVAILABLE
    http_status = 503
    message = "Vault service is unavailable"


class DatabaseError(BaseAppException):
    """Database operation failed."""

    code = ErrorCode.DATABASE_ERROR
    http_status = 500
    message = "Database operation failed"


class CacheError(BaseAppException):
    """Cache operation failed."""

    code = ErrorCode.CACHE_ERROR
    http_status = 500
    message = "Cache operation failed"


# ============================================================================
# Provisioning Exceptions
# ============================================================================

class ProvisioningError(BaseAppException):
    """Provisioning operation failed."""

    code = ErrorCode.PROVISIONING_ERROR
    http_status = 500
    message = "Failed to provision resources"


class SchemaCreateFailedError(ProvisioningError):
    """Failed to create database schema."""

    code = ErrorCode.SCHEMA_CREATE_FAILED
    message = "Failed to create database schema"


class TableCreateFailedError(ProvisioningError):
    """Failed to create database table."""

    code = ErrorCode.TABLE_CREATE_FAILED
    message = "Failed to create database table"


# ============================================================================
# Rate Limiting
# ============================================================================

class RateLimitedError(BaseAppException):
    """Rate limit exceeded."""

    code = ErrorCode.RATE_LIMITED
    http_status = 429
    message = "Rate limit exceeded"


# ============================================================================
# Server Errors
# ============================================================================

class InternalError(BaseAppException):
    """Internal server error."""

    code = ErrorCode.INTERNAL_ERROR
    http_status = 500
    message = "An internal error occurred"


class ServiceUnavailableError(BaseAppException):
    """Service temporarily unavailable."""

    code = ErrorCode.SERVICE_UNAVAILABLE
    http_status = 503
    message = "Service temporarily unavailable"

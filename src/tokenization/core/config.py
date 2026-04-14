"""Configuration management for tokenization system."""

from dataclasses import dataclass, field
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class CacheConfig:
    """Cache configuration."""

    enabled: bool = True
    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: str | None = None
    default_ttl: int = 60  # seconds
    max_connections: int = 50


@dataclass(frozen=True)
class VaultConfig:
    """HashiCorp Vault configuration."""

    enabled: bool = True
    url: str = "http://localhost:8200"
    transit_path: str = "transit"
    key_name: str = "tokenization-dek"
    token: str | None = None
    token_path: str | None = None  # Read token from file
    timeout: int = 30
    max_retries: int = 3


@dataclass(frozen=True)
class DatabaseConfig:
    """Database configuration."""

    host: str
    port: int
    database: str
    username: str
    password: str
    pool_size: int = 20
    max_overflow: int = 10
    pool_timeout: int = 30
    pool_recycle: int = 3600
    echo: bool = False


@dataclass(frozen=True)
class TokenConfig:
    """Token generation configuration."""

    length: int = 36
    prefix: str = "tok_"
    charset: str = "base64url"
    include_timestamp: bool = True
    include_checksum: bool = True


@dataclass(frozen=True)
class AuditConfig:
    """Audit logging configuration."""

    enabled: bool = True
    batch_size: int = 100
    batch_timeout: int = 1  # seconds
    retention_days: int = 2555  # 7 years
    async_write: bool = True


@dataclass(frozen=True)
class ProvisioningConfig:
    """Auto-provisioning configuration."""

    enabled: bool = True
    lock_timeout: int = 30  # seconds
    max_retries: int = 3


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="TOKEN_",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Tokenization System"
    app_version: str = "1.0.0"
    environment: str = Field(default="development", pattern="^(development|staging|production)$")
    debug: bool = False

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    api_workers: int = 1
    api_reload: bool = False

    # Security
    secret_key: SecretStr = Field(default=SecretStr("change-me-in-production"))
    jwt_algorithm: str = "HS256"
    jwt_expiration: int = 86400  # 24 hours
    api_key_header: str = "X-API-Key"

    # Admin DB
    admin_db_host: str = "localhost"
    admin_db_port: int = 5432
    admin_db_database: str = "tokenization_admin"
    admin_db_username: str = "postgres"
    admin_db_password: SecretStr = Field(default=SecretStr("postgres"))
    admin_db_pool_size: int = 10
    admin_db_pool_overflow: int = 5

    # Tokenization DB
    token_db_host: str = "localhost"
    token_db_port: int = 5432
    token_db_database: str = "tokenization_data"
    token_db_username: str = "postgres"
    token_db_password: SecretStr = Field(default=SecretStr("postgres"))
    token_db_pool_size: int = 50
    token_db_pool_overflow: int = 10

    # Replica DB (optional)
    token_db_replica_host: str | None = None
    token_db_replica_port: int | None = None
    admin_db_replica_host: str | None = None
    admin_db_replica_port: int | None = None

    # Vault
    vault_enabled: bool = True
    vault_url: str = "http://localhost:8200"
    vault_transit_path: str = "transit"
    vault_key_name: str = "tokenization-dek"
    vault_token: SecretStr | None = None
    vault_token_path: str | None = None
    vault_timeout: int = 30
    vault_max_retries: int = 3

    # Redis/Cache
    cache_enabled: bool = True
    cache_host: str = "localhost"
    cache_port: int = 6379
    cache_db: int = 0
    cache_password: str | None = None
    cache_default_ttl: int = 60
    cache_max_connections: int = 50

    # Token
    token_length: int = 36
    token_prefix: str = "tok_"
    token_include_timestamp: bool = True
    token_include_checksum: bool = True

    # Audit
    audit_enabled: bool = True
    audit_batch_size: int = 100
    audit_batch_timeout: int = 1
    audit_retention_days: int = 2555

    # Provisioning
    provisioning_enabled: bool = True
    provisioning_lock_timeout: int = 30
    provisioning_max_retries: int = 3

    # Rate limiting
    rate_limit_enabled: bool = True
    rate_limit_default: int = 1000  # per hour
    rate_limit_tokenize: int = 1000
    rate_limit_detokenize: int = 5000
    rate_limit_admin: int = 100

    # Tracing
    tracing_enabled: bool = False
    tracing_endpoint: str = "http://localhost:4318"
    tracing_service_name: str = "tokenization-system"

    @field_validator("jwt_expiration", "audit_retention_days", "cache_default_ttl")
    @classmethod
    def validate_positive_int(cls, v: int) -> int:
        """Validate that the value is a positive integer."""
        if v <= 0:
            raise ValueError("must be a positive integer")
        return v

    def get_admin_db_config(self) -> DatabaseConfig:
        """Get admin database configuration."""
        return DatabaseConfig(
            host=self.admin_db_host,
            port=self.admin_db_port,
            database=self.admin_db_database,
            username=self.admin_db_username,
            password=self.admin_db_password.get_secret_value(),
            pool_size=self.admin_db_pool_size,
            max_overflow=self.admin_db_pool_overflow,
        )

    def get_token_db_config(self) -> DatabaseConfig:
        """Get tokenization database configuration."""
        return DatabaseConfig(
            host=self.token_db_host,
            port=self.token_db_port,
            database=self.token_db_database,
            username=self.token_db_username,
            password=self.token_db_password.get_secret_value(),
            pool_size=self.token_db_pool_size,
            max_overflow=self.token_db_pool_overflow,
        )

    def get_cache_config(self) -> CacheConfig:
        """Get cache configuration."""
        return CacheConfig(
            enabled=self.cache_enabled,
            host=self.cache_host,
            port=self.cache_port,
            db=self.cache_db,
            password=self.cache_password,
            default_ttl=self.cache_default_ttl,
            max_connections=self.cache_max_connections,
        )

    def get_vault_config(self) -> VaultConfig:
        """Get Vault configuration."""
        token = self.vault_token.get_secret_value() if self.vault_token else None
        return VaultConfig(
            enabled=self.vault_enabled,
            url=self.vault_url,
            transit_path=self.vault_transit_path,
            key_name=self.vault_key_name,
            token=token,
            token_path=self.vault_token_path,
            timeout=self.vault_timeout,
            max_retries=self.vault_max_retries,
        )

    def get_token_config(self) -> TokenConfig:
        """Get token configuration."""
        return TokenConfig(
            length=self.token_length,
            prefix=self.token_prefix,
            include_timestamp=self.token_include_timestamp,
            include_checksum=self.token_include_checksum,
        )

    def get_audit_config(self) -> AuditConfig:
        """Get audit configuration."""
        return AuditConfig(
            enabled=self.audit_enabled,
            batch_size=self.audit_batch_size,
            batch_timeout=self.audit_batch_timeout,
            retention_days=self.audit_retention_days,
        )

    def get_provisioning_config(self) -> ProvisioningConfig:
        """Get provisioning configuration."""
        return ProvisioningConfig(
            enabled=self.provisioning_enabled,
            lock_timeout=self.provisioning_lock_timeout,
            max_retries=self.provisioning_max_retries,
        )


# Global settings instance
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get global settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Reload settings from environment."""
    global _settings
    _settings = Settings()
    return _settings

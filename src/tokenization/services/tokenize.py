"""Tokenize service for encrypting and storing sensitive data."""

import base64
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from tokenization.core.config import TokenConfig, get_settings
from tokenization.core.vault import VaultTransitClient, VaultTransitError
from tokenization.exceptions import (
    PermissionDeniedError as AppPermissionDenied,
    SystemNotFoundError,
    DomainNotFoundError,
    TokenizationError,
    EncryptionFailedError,
    TableCreateFailedError,
    VaultError,
    VaultUnavailableError,
)
from tokenization.models.admin import Domain, System
from tokenization.models.schemas import (
    TokenizeOptions,
    TokenizeRequest,
    TokenizeResponse,
    TokenizeResultItem,
    TokenizeSummary,
)
from tokenization.services.audit import AuditEvent, AuditEventType, get_audit_service
from tokenization.services.permission import PermissionService, get_permission_service
from tokenization.services.provisioning import ProvisioningService


class TokenizeService:
    """Service for tokenizing sensitive data."""

    def __init__(
        self,
        vault_client: VaultTransitClient | None = None,
        permission_service: PermissionService | None = None,
        provisioning_service: ProvisioningService | None = None,
        token_config: TokenConfig | None = None,
    ) -> None:
        """Initialize tokenize service.

        Args:
            vault_client: Vault client for encryption
            permission_service: Permission service
            provisioning_service: Provisioning service
            token_config: Token configuration
        """
        from tokenization.core.vault import get_vault_client

        self.vault = vault_client or get_vault_client()
        self.permission = permission_service or get_permission_service()
        self.provisioning = provisioning_service or ProvisioningService()
        self.token_config = token_config or get_settings().get_token_config()
        self.audit = get_audit_service()

    def _generate_token(self) -> str:
        """Generate a unique token.

        Returns:
            Generated token
        """
        token_uuid = uuid4()
        token_bytes = token_uuid.bytes
        token_b64 = base64.urlsafe_b64encode(token_bytes).decode("ascii").rstrip("=")

        parts = [self.token_config.prefix, token_b64]

        if self.token_config.include_timestamp:
            timestamp = int(datetime.now(timezone.utc).timestamp())
            parts.append(str(timestamp))

        if self.token_config.include_checksum:
            checksum = token_uuid.hex[-4:]
            parts.append(checksum)

        return "_".join(parts)

    async def tokenize(
        self,
        admin_session: AsyncSession,
        token_session: AsyncSession,
        request: TokenizeRequest,
        user_id: int,
        request_id: UUID | None = None,
        trace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenizeResponse:
        """Tokenize data.

        Args:
            admin_session: Admin DB session
            token_session: Token DB session
            request: Tokenize request
            user_id: User ID
            request_id: Request ID
            trace_id: Trace ID
            ip_address: Client IP
            user_agent: Client user agent

        Returns:
            Tokenize response

        Raises:
            AppPermissionDenied: If user lacks permission
            SystemNotFoundError: If system not found
            DomainNotFoundError: If domain not found
            TokenizationError: If tokenization fails
        """
        start_time = datetime.now(timezone.utc)
        request_id = request_id or uuid4()
        trace_id = trace_id or uuid4()

        auth_status = "denied"
        status = "failed"
        error_message = None
        system: System | None = None
        domain: Domain | None = None
        results = []
        successful = 0
        failed = 0

        try:
            # 1. Validate and get system
            system = await self._get_system(admin_session, request.system)
            if not system:
                raise SystemNotFoundError(
                    message=f"System not found: {request.system}",
                    details={"system": request.system},
                )

            # 2. Validate and get domain
            domain = await self._get_domain(admin_session, system.id, request.domain)
            if not domain:
                raise DomainNotFoundError(
                    message=f"Domain not found: {request.domain}",
                    details={
                        "system": request.system,
                        "domain": request.domain,
                    },
                )

            # 3. Check permission
            perm_result = await self.permission.check_permission(
                admin_session,
                user_id,
                "domain.tokenize",
                system_id=system.id,
                domain_id=domain.id,
            )

            if not perm_result.granted:
                raise AppPermissionDenied(
                    message=f"Permission denied for {request.system}.{request.domain}",
                    details={
                        "system": request.system,
                        "domain": request.domain,
                        "required_permission": "domain.tokenize",
                        "reason": perm_result.reason,
                    },
                )

            auth_status = "allowed"

            # 4. Ensure schema and table exist (auto-provision)
            schema_name = system.schema_name
            table_name = f"{request.domain}_{request.version}"

            await self.provisioning.ensure_schema_and_table(
                token_session,
                schema_name,
                table_name,
            )

            # 5. Process each data item
            for item in request.data:
                try:
                    result = await self._tokenize_item(
                        token_session,
                        schema_name,
                        table_name,
                        item,
                        user_id,
                        request.options,
                    )
                    results.append(result)
                    successful += 1
                except Exception as e:
                    failed += 1
                    error_message = str(e)
                    results.append(
                        TokenizeResultItem(
                            field=item.field,
                            token="",
                            checksum="",
                            metadata=item.metadata,
                        )
                    )

            status = "success" if failed == 0 else "partial" if successful > 0 else "failed"

        except AppPermissionDenied:
            # Re-raise permission denied errors
            status = "failed"
            error_message = "Permission denied"
            raise

        except (SystemNotFoundError, DomainNotFoundError):
            # Re-raise not found errors
            status = "failed"
            error_message = "Resource not found"
            raise

        except VaultTransitError as e:
            # Wrap Vault errors
            status = "failed"
            error_message = f"Vault error: {e}"
            raise VaultError(
                message=f"Encryption service error: {e}",
                details={"vault_error": str(e)},
            ) from e

        except SQLAlchemyError as e:
            # Wrap database errors
            status = "failed"
            error_message = f"Database error: {e}"
            raise TokenizationError(
                message=f"Failed to store tokenized data: {e}",
                details={"database_error": str(e)},
            ) from e

        except Exception as e:
            # Wrap unexpected errors
            status = "failed"
            error_message = f"Unexpected error: {e}"
            raise TokenizationError(
                message=f"Tokenization failed: {e}",
                details={"error_type": type(e).__name__},
            ) from e

        finally:
            # Always write audit log
            duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)

            try:
                await self.audit.log_tokenize(
                    user_id=user_id,
                    system_id=system.id if system else None,
                    domain_id=domain.id if domain else None,
                    version=request.version,
                    total_tokens=len(request.data),
                    auth_status=auth_status,
                    status=status,
                    duration_ms=duration_ms,
                    request_id=request_id,
                    trace_id=trace_id,
                    error_message=error_message,
                    request_metadata={
                        "system": request.system,
                        "domain": request.domain,
                        "fields": [item.field for item in request.data],
                    },
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
            except Exception:
                # Don't fail the request if audit logging fails
                pass

        return TokenizeResponse(
            system=request.system,
            domain=request.domain,
            version=request.version,
            results=results,
            summary=TokenizeSummary(
                total=len(request.data),
                successful=successful,
                failed=failed,
            ),
        )

    async def _tokenize_item(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
        item,
        user_id: int,
        options: TokenizeOptions,
    ) -> TokenizeResultItem:
        """Tokenize a single data item.

        Args:
            session: Token DB session
            schema_name: Schema name
            table_name: Table name
            item: Item to tokenize
            user_id: User ID
            options: Tokenize options

        Returns:
            Tokenize result

        Raises:
            EncryptionFailedError: If encryption fails
        """
        # Generate token
        token = self._generate_token()

        # Prepare data for encryption
        plaintext_data = {
            "field": item.field,
            "value": item.value,
        }
        plaintext_bytes = json.dumps(plaintext_data).encode("utf-8")

        # Associated data for authentication
        associated_data = json.dumps({
            "field": item.field,
            "user_id": user_id,
        }).encode("utf-8")

        # Encrypt using Vault
        try:
            encryption_result = await self.vault.encrypt_data(
                plaintext=plaintext_bytes,
                associated_data=associated_data,
            )
        except VaultTransitError as e:
            raise EncryptionFailedError(
                message="Failed to encrypt data with Vault",
                details={"vault_error": str(e)},
            ) from e

        # Compute checksum
        checksum = self.vault.compute_checksum(plaintext_bytes)

        # Prepare metadata
        metadata = item.metadata.model_dump() if item.metadata else {}

        # Insert into database
        insert_query = text(
            f"""
            INSERT INTO {schema_name}.{table_name}
            (token, encrypted_data, encrypted_dek, key_version, checksum, created_by, metadata, status)
            VALUES (:token, :encrypted_data, :encrypted_dek, :key_version, :checksum, :created_by, :metadata, :status)
            RETURNING id, created_at
            """
        )

        try:
            result = await session.execute(
                insert_query,
                {
                    "token": token,
                    "encrypted_data": encryption_result.ciphertext,
                    "encrypted_dek": encryption_result.encrypted_dek,
                    "key_version": encryption_result.key_version,
                    "checksum": checksum,
                    "created_by": user_id,
                    "metadata": json.dumps(metadata),
                    "status": "active",
                },
            )
            await session.commit()
        except SQLAlchemyError as e:
            await session.rollback()
            raise TokenizationError(
                message="Failed to store token data",
                details={"table": f"{schema_name}.{table_name}", "error": str(e)},
            ) from e

        return TokenizeResultItem(
            field=item.field,
            token=token,
            checksum=checksum,
            metadata=item.metadata,
        )

    async def _get_system(
        self,
        session: AsyncSession,
        system_slug: str,
    ) -> System | None:
        """Get system by slug.

        Args:
            session: Admin DB session
            system_slug: System slug

        Returns:
            System or None
        """
        result = await session.execute(
            select(System).where(
                and_(
                    System.slug == system_slug,
                    System.status == "active",
                )
            )
        )
        return result.scalar_one_or_none()

    async def _get_domain(
        self,
        session: AsyncSession,
        system_id: int,
        domain_slug: str,
    ) -> Domain | None:
        """Get domain by slug within system.

        Args:
            session: Admin DB session
            system_id: System ID
            domain_slug: Domain slug

        Returns:
            Domain or None
        """
        result = await session.execute(
            select(Domain).where(
                and_(
                    Domain.system_id == system_id,
                    Domain.slug == domain_slug,
                    Domain.status == "active",
                )
            )
        )
        return result.scalar_one_or_none()


# Global instance
_tokenize_service: TokenizeService | None = None


def get_tokenize_service() -> TokenizeService:
    """Get global tokenize service instance.

    Returns:
        Tokenize service
    """
    global _tokenize_service
    if _tokenize_service is None:
        _tokenize_service = TokenizeService()
    return _tokenize_service

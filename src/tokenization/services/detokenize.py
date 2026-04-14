"""Detokenize service for decrypting tokens."""

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from tokenization.core.vault import VaultTransitClient, VaultTransitError
from tokenization.exceptions import (
    PermissionDeniedError as AppPermissionDenied,
    SystemNotFoundError,
    DomainNotFoundError,
    TokenNotFoundError,
    DetokenizationError,
    DecryptionFailedError,
    VaultError,
)
from tokenization.models.admin import Domain, System
from tokenization.models.schemas import (
    DetokenizeItem,
    DetokenizeRequest,
    DetokenizeResponse,
    DetokenizeResultItem,
    DetokenizeSummary,
    NotFoundItem,
)
from tokenization.services.permission import PermissionService, get_permission_service
from tokenization.services.audit import get_audit_service


class DetokenizeService:
    """Service for detokenizing tokens back to original values."""

    def __init__(
        self,
        vault_client: VaultTransitClient | None = None,
        permission_service: PermissionService | None = None,
    ) -> None:
        """Initialize detokenize service.

        Args:
            vault_client: Vault client for decryption
            permission_service: Permission service
        """
        from tokenization.core.vault import get_vault_client

        self.vault = vault_client or get_vault_client()
        self.permission = permission_service or get_permission_service()
        self.audit = get_audit_service()

    async def detokenize(
        self,
        admin_session: AsyncSession,
        token_session: AsyncSession,
        request: DetokenizeRequest,
        user_id: int,
        request_id: UUID | None = None,
        trace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> DetokenizeResponse:
        """Detokenize tokens.

        Args:
            admin_session: Admin DB session
            token_session: Token DB session
            request: Detokenize request
            user_id: User ID
            request_id: Request ID
            trace_id: Trace ID
            ip_address: Client IP
            user_agent: Client user agent

        Returns:
            Detokenize response

        Raises:
            AppPermissionDenied: If user lacks permission
            SystemNotFoundError: If system not found
            DomainNotFoundError: If domain not found
            DetokenizationError: If detokenization fails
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
        not_found_list = []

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
                "domain.detokenize",
                system_id=system.id,
                domain_id=domain.id,
            )

            if not perm_result.granted:
                raise AppPermissionDenied(
                    message=f"Permission denied for {request.system}.{request.domain}",
                    details={
                        "system": request.system,
                        "domain": request.domain,
                        "required_permission": "domain.detokenize",
                        "reason": perm_result.reason,
                    },
                )

            auth_status = "allowed"

            # 4. Build table name
            schema_name = system.schema_name
            table_name = f"{request.domain}_{request.version}"

            # 5. Process each token
            for item in request.tokens:
                try:
                    result = await self._detokenize_item(
                        token_session,
                        schema_name,
                        table_name,
                        item,
                    )
                    if result is None:
                        # Token not found
                        not_found_list.append(
                            NotFoundItem(field=item.field, token=item.token)
                        )
                        failed += 1
                    else:
                        results.append(result)
                        successful += 1
                except TokenNotFoundError:
                    # Token doesn't exist
                    not_found_list.append(
                        NotFoundItem(field=item.field, token=item.token)
                    )
                    failed += 1
                except VaultTransitError as e:
                    # Vault decryption error
                    failed += 1
                    error_message = f"Decryption error: {e}"
                    results.append(
                        DetokenizeResultItem(
                            field=item.field,
                            token=item.token,
                            value="",
                            metadata={},
                            created_at=datetime.now(timezone.utc),
                        )
                    )
                except Exception as e:
                    failed += 1
                    error_message = str(e)

            status = "success" if failed == 0 else "partial" if successful > 0 else "failed"

        except AppPermissionDenied:
            status = "failed"
            error_message = "Permission denied"
            raise

        except (SystemNotFoundError, DomainNotFoundError):
            status = "failed"
            error_message = "Resource not found"
            raise

        except VaultTransitError as e:
            status = "failed"
            error_message = f"Vault error: {e}"
            raise VaultError(
                message=f"Decryption service error: {e}",
                details={"vault_error": str(e)},
            ) from e

        except SQLAlchemyError as e:
            status = "failed"
            error_message = f"Database error: {e}"
            raise DetokenizationError(
                message=f"Failed to retrieve token data: {e}",
                details={"database_error": str(e)},
            ) from e

        except Exception as e:
            status = "failed"
            error_message = f"Unexpected error: {e}"
            raise DetokenizationError(
                message=f"Detokenization failed: {e}",
                details={"error_type": type(e).__name__},
            ) from e

        finally:
            # Always write audit log
            duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)

            try:
                await self.audit.log_detokenize(
                    user_id=user_id,
                    system_id=system.id if system else None,
                    domain_id=domain.id if domain else None,
                    version=request.version,
                    total_tokens=len(request.tokens),
                    auth_status=auth_status,
                    status=status,
                    duration_ms=duration_ms,
                    request_id=request_id,
                    trace_id=trace_id,
                    error_message=error_message,
                    request_metadata={
                        "system": request.system,
                        "domain": request.domain,
                        "token_count": len(request.tokens),
                    },
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
            except Exception:
                # Don't fail the request if audit logging fails
                pass

        return DetokenizeResponse(
            system=request.system,
            domain=request.domain,
            version=request.version,
            results=results,
            summary=DetokenizeSummary(
                total=len(request.tokens),
                successful=successful,
                failed=failed,
                not_found=not_found_list,
            ),
        )

    async def _detokenize_item(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
        item: DetokenizeItem,
    ) -> DetokenizeResultItem | None:
        """Detokenize a single token.

        Args:
            session: Token DB session
            schema_name: Schema name
            table_name: Table name
            item: Item to detokenize

        Returns:
            Detokenize result or None if token not found

        Raises:
            TokenNotFoundError: If token doesn't exist
            DecryptionFailedError: If decryption fails
        """
        # Query token data
        query = text(
            f"""
            SELECT token, encrypted_data, encrypted_dek, nonce, key_version, checksum,
                   created_at, metadata
            FROM {schema_name}.{table_name}
            WHERE token = :token AND status = 'active'
            LIMIT 1
            """
        )

        try:
            result = await session.execute(query, {"token": item.token})
        except SQLAlchemyError as e:
            raise DetokenizationError(
                message="Database query failed",
                details={"table": f"{schema_name}.{table_name}", "error": str(e)},
            ) from e

        row = result.one_or_none()

        if row is None:
            raise TokenNotFoundError(
                message=f"Token not found or has been revoked",
                details={"token": item.token[:20] + "..." if len(item.token) > 20 else item.token},
            )

        token, encrypted_data, encrypted_dek, nonce, key_version, checksum, created_at, metadata = row

        # Decrypt DEK from Vault
        try:
            plaintext_dek = await self.vault.decrypt_dek(encrypted_dek)
        except VaultTransitError as e:
            raise DecryptionFailedError(
                message="Failed to decrypt DEK from Vault",
                details={"key_version": key_version, "vault_error": str(e)},
            ) from e

        # Decrypt data
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM

            aesgcm = AESGCM(plaintext_dek)
            associated_data = json.dumps({"field": item.field}).encode("utf-8")

            plaintext_bytes = aesgcm.decrypt(nonce, encrypted_data, associated_data)
            plaintext_data = json.loads(plaintext_bytes.decode("utf-8"))

            value = plaintext_data.get("value", "")
            token_metadata = metadata if isinstance(metadata, dict) else {}

        except Exception as e:
            raise DecryptionFailedError(
                message="Failed to decrypt data",
                details={"reason": str(e)},
            ) from e

        return DetokenizeResultItem(
            field=item.field,
            token=item.token,
            value=value,
            metadata=token_metadata,
            created_at=created_at,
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
_detokenize_service: DetokenizeService | None = None


def get_detokenize_service() -> DetokenizeService:
    """Get global detokenize service instance.

    Returns:
        Detokenize service
    """
    global _detokenize_service
    if _detokenize_service is None:
        _detokenize_service = DetokenizeService()
    return _detokenize_service

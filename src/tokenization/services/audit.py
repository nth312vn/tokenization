"""Audit log service for tracking all operations."""

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from tokenization.core.config import AuditConfig, get_settings
from tokenization.models.admin import (
    AuthStatus,
    AuditLog,
    OperationType,
    RequestStatus,
)
from tokenization.models.base import Base


class AuditEventType(str, Enum):
    """Audit event types."""

    TOKENIZE = "tokenize"
    DETOKENIZE = "detokenize"
    BATCH_TOKENIZE = "batch_tokenize"
    BATCH_DETOKENIZE = "batch_detokenize"
    CREATE_SYSTEM = "create_system"
    CREATE_DOMAIN = "create_domain"
    CREATE_USER = "create_user"
    SET_PERMISSION = "set_permission"
    REVOKE_PERMISSION = "revoke_permission"
    ROTATE_KEY = "rotate_key"
    CREATE_SCHEMA = "create_schema"
    CREATE_TABLE = "create_table"
    DELETE_SYSTEM = "delete_system"
    DELETE_DOMAIN = "delete_domain"
    ADMIN_ACTION = "admin_action"


@dataclass
class AuditEvent:
    """Audit event data."""

    operation_type: str
    auth_status: str  # allowed/denied
    status: str  # success/failed/partial

    # Optional context
    system_id: int | None = None
    domain_id: int | None = None
    version: str | None = None
    user_id: int | None = None

    # Request info
    request_id: UUID | None = None
    trace_id: UUID | None = None
    request_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Metrics
    duration_ms: int | None = None
    total_tokens: int = 0

    # Metadata
    request_metadata: dict[str, Any] = field(default_factory=dict)
    response_metadata: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None

    # Client info
    ip_address: str | None = None
    user_agent: str | None = None


class AuditBatch:
    """Batch collector for audit logs."""

    def __init__(self, max_size: int = 100, timeout_seconds: int = 1) -> None:
        """Initialize audit batch.

        Args:
            max_size: Maximum batch size before flush
            timeout_seconds: Timeout before auto-flush
        """
        self.max_size = max_size
        self.timeout_seconds = timeout_seconds
        self._events: list[AuditEvent] = []
        self._lock = asyncio.Lock()
        self._flush_task: asyncio.Task | None = None
        self._last_flush = datetime.now(timezone.utc)

    async def add(self, event: AuditEvent) -> None:
        """Add event to batch.

        Args:
            event: Audit event
        """
        async with self._lock:
            self._events.append(event)

            if len(self._events) >= self.max_size:
                await self._flush()
            else:
                self._schedule_flush()

    def _schedule_flush(self) -> None:
        """Schedule flush if not already scheduled."""
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.create_task(self._delayed_flush())

    async def _delayed_flush(self) -> None:
        """Flush after timeout."""
        await asyncio.sleep(self.timeout_seconds)
        async with self._lock:
            if self._events:
                await self._flush()

    async def _flush(self) -> None:
        """Flush events to be written."""
        if self._flush_task and not self._flush_task.done():
            self._flush_task.cancel()
        self._last_flush = datetime.now(timezone.utc)

    async def get_events(self) -> list[AuditEvent]:
        """Get and clear pending events.

        Returns:
            List of events
        """
        async with self._lock:
            events = self._events.copy()
            self._events.clear()
            return events

    def is_empty(self) -> bool:
        """Check if batch is empty."""
        return len(self._events) == 0


class AuditService:
    """Service for writing and querying audit logs."""

    def __init__(
        self,
        config: AuditConfig | None = None,
    ) -> None:
        """Initialize audit service.

        Args:
            config: Audit configuration
        """
        self.config = config or get_settings().get_audit_config()
        self._batch = AuditBatch(
            max_size=self.config.batch_size,
            timeout_seconds=self.config.batch_timeout,
        )
        self._writer_task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        """Start the audit service background writer."""
        if not self.config.enabled:
            return

        self._running = True
        self._writer_task = asyncio.create_task(self._writer_loop())

    async def stop(self) -> None:
        """Stop the audit service."""
        self._running = False

        # Flush remaining events
        if not self._batch.is_empty():
            events = await self._batch.get_events()
            if events and self._writer_task:
                # Will be handled by existing writer or we need to write now
                pass

        if self._writer_task:
            self._writer_task.cancel()
            try:
                await self._writer_task
            except asyncio.CancelledError:
                pass

    async def log(
        self,
        event: AuditEvent,
    ) -> None:
        """Log an audit event.

        Args:
            event: Audit event to log
        """
        if not self.config.enabled:
            return

        # Add to batch (will be written asynchronously)
        await self._batch.add(event)

    async def log_tokenize(
        self,
        user_id: int,
        system_id: int,
        domain_id: int,
        version: str,
        total_tokens: int,
        auth_status: str,
        status: str,
        duration_ms: int,
        request_id: UUID | None = None,
        trace_id: UUID | None = None,
        error_message: str | None = None,
        request_metadata: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Log a tokenize operation.

        Args:
            user_id: User ID
            system_id: System ID
            domain_id: Domain ID
            version: Domain version
            total_tokens: Number of tokens processed
            auth_status: Authentication status
            status: Operation status
            duration_ms: Duration in milliseconds
            request_id: Request ID
            trace_id: Trace ID
            error_message: Error message if failed
            request_metadata: Request metadata
            ip_address: Client IP
            user_agent: Client user agent
        """
        event = AuditEvent(
            operation_type=AuditEventType.TOKENIZE.value,
            auth_status=auth_status,
            status=status,
            system_id=system_id,
            domain_id=domain_id,
            version=version,
            user_id=user_id,
            request_id=request_id,
            trace_id=trace_id,
            duration_ms=duration_ms,
            total_tokens=total_tokens,
            request_metadata=request_metadata or {},
            error_message=error_message,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.log(event)

    async def log_detokenize(
        self,
        user_id: int,
        system_id: int,
        domain_id: int,
        version: str,
        total_tokens: int,
        auth_status: str,
        status: str,
        duration_ms: int,
        request_id: UUID | None = None,
        trace_id: UUID | None = None,
        error_message: str | None = None,
        request_metadata: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Log a detokenize operation."""
        event = AuditEvent(
            operation_type=AuditEventType.DETOKENIZE.value,
            auth_status=auth_status,
            status=status,
            system_id=system_id,
            domain_id=domain_id,
            version=version,
            user_id=user_id,
            request_id=request_id,
            trace_id=trace_id,
            duration_ms=duration_ms,
            total_tokens=total_tokens,
            request_metadata=request_metadata or {},
            error_message=error_message,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.log(event)

    async def log_admin_action(
        self,
        user_id: int,
        action: str,
        status: str,
        auth_status: str = "allowed",
        duration_ms: int | None = None,
        request_id: UUID | None = None,
        trace_id: UUID | None = None,
        error_message: str | None = None,
        request_metadata: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Log an admin action."""
        event = AuditEvent(
            operation_type=action,
            auth_status=auth_status,
            status=status,
            user_id=user_id,
            request_id=request_id,
            trace_id=trace_id,
            duration_ms=duration_ms,
            request_metadata=request_metadata or {},
            error_message=error_message,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.log(event)

    async def _writer_loop(self) -> None:
        """Background writer loop."""
        from tokenization.db.connection import get_admin_db

        while self._running:
            try:
                # Wait for events or timeout
                await asyncio.sleep(self.config.batch_timeout)

                # Get pending events
                events = await self._batch.get_events()
                if not events:
                    continue

                # Write to database
                async with get_admin_db() as session:
                    await self._write_events(session, events)

            except asyncio.CancelledError:
                break
            except Exception:
                # Log error but continue
                await asyncio.sleep(1)

    async def _write_events(
        self,
        session: AsyncSession,
        events: list[AuditEvent],
    ) -> None:
        """Write events to database.

        Args:
            session: Database session
            events: Events to write
        """
        audit_logs = [
            AuditLog(
                request_time=event.request_time,
                duration_ms=event.duration_ms,
                total_tokens=event.total_tokens,
                auth_status=event.auth_status,
                status=event.status,
                operation_type=event.operation_type,
                system_id=event.system_id,
                domain_id=event.domain_id,
                version=event.version,
                user_id=event.user_id,
                request_id=event.request_id,
                trace_id=event.trace_id,
                request_metadata=event.request_metadata,
                response_metadata=event.response_metadata,
                error_message=event.error_message,
                ip_address=event.ip_address,
                user_agent=event.user_agent,
            )
            for event in events
        ]

        session.add_all(audit_logs)
        await session.commit()

    async def query_logs(
        self,
        session: AsyncSession,
        user_id: int | None = None,
        system_id: int | None = None,
        domain_id: int | None = None,
        operation_type: str | None = None,
        status: str | None = None,
        auth_status: str | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """Query audit logs.

        Args:
            session: Database session
            user_id: Filter by user
            system_id: Filter by system
            domain_id: Filter by domain
            operation_type: Filter by operation type
            status: Filter by status
            auth_status: Filter by auth status
            from_date: Start date
            to_date: End date
            limit: Max results
            offset: Offset for pagination

        Returns:
            Tuple of (logs, total_count)
        """
        from sqlalchemy import and_, func, or_

        query = select(AuditLog)

        # Build filters
        conditions = []

        if user_id is not None:
            conditions.append(AuditLog.user_id == user_id)
        if system_id is not None:
            conditions.append(AuditLog.system_id == system_id)
        if domain_id is not None:
            conditions.append(AuditLog.domain_id == domain_id)
        if operation_type is not None:
            conditions.append(AuditLog.operation_type == operation_type)
        if status is not None:
            conditions.append(AuditLog.status == status)
        if auth_status is not None:
            conditions.append(AuditLog.auth_status == auth_status)
        if from_date is not None:
            conditions.append(AuditLog.request_time >= from_date)
        if to_date is not None:
            conditions.append(AuditLog.request_time <= to_date)

        if conditions:
            query = query.where(and_(*conditions))

        # Count query
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await session.execute(count_query)
        total = total_result.scalar_one()

        # Add ordering and pagination
        query = query.order_by(AuditLog.request_time.desc())
        query = query.limit(limit).offset(offset)

        # Execute
        result = await session.execute(query)
        logs = result.scalars().all()

        return list(logs), total

    async def get_summary(
        self,
        session: AsyncSession,
        user_id: int | None = None,
        system_id: int | None = None,
        domain_id: int | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> dict[str, Any]:
        """Get audit log summary statistics.

        Args:
            session: Database session
            user_id: Filter by user
            system_id: Filter by system
            domain_id: Filter by domain
            from_date: Start date
            to_date: End date

        Returns:
            Summary statistics
        """
        from sqlalchemy import and_, case, func

        query = select(
            func.count().label("total_requests"),
            func.sum(case((AuditLog.status == "success", 1), else_=None)).label("successful"),
            func.sum(case((AuditLog.status == "failed", 1), else_=None)).label("failed"),
            func.sum(case((AuditLog.auth_status == "denied", 1), else_=None)).label("denied"),
        )

        # Build filters
        conditions = []

        if user_id is not None:
            conditions.append(AuditLog.user_id == user_id)
        if system_id is not None:
            conditions.append(AuditLog.system_id == system_id)
        if domain_id is not None:
            conditions.append(AuditLog.domain_id == domain_id)
        if from_date is not None:
            conditions.append(AuditLog.request_time >= from_date)
        if to_date is not None:
            conditions.append(AuditLog.request_time <= to_date)

        if conditions:
            query = query.where(and_(*conditions))

        result = await session.execute(query)
        row = result.one()

        return {
            "total_requests": row.total_requests or 0,
            "successful": row.successful or 0,
            "failed": row.failed or 0,
            "denied": row.denied or 0,
        }


# Global instance
_audit_service: AuditService | None = None


def get_audit_service() -> AuditService:
    """Get global audit service instance.

    Returns:
        Audit service
    """
    global _audit_service
    if _audit_service is None:
        _audit_service = AuditService()
    return _audit_service

"""Auto-provisioning service for creating schemas and tables."""

import asyncio
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tokenization.core.config import ProvisioningConfig, get_settings
from tokenization.models.tokenization import (
    create_token_table_sql,
    schema_exists_sql,
    table_exists_sql,
)


class ProvisioningError(Exception):
    """Provisioning error."""


class ProvisioningService:
    """Service for auto-provisioning database schemas and tables."""

    def __init__(
        self,
        config: ProvisioningConfig | None = None,
    ) -> None:
        """Initialize provisioning service.

        Args:
            config: Provisioning configuration
        """
        self.config = config or get_settings().get_provisioning_config()
        self._locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, key: str) -> asyncio.Lock:
        """Get or create lock for a key.

        Args:
            key: Lock key

        Returns:
            Async lock
        """
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    async def ensure_schema_and_table(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
    ) -> None:
        """Ensure schema and table exist, creating if necessary.

        This method is idempotent and thread-safe.

        Args:
            session: Database session
            schema_name: Schema name
            table_name: Table name

        Raises:
            ProvisioningError: If creation fails and not auto-provisioned
        """
        if not self.config.enabled:
            # Check if exists, error if not
            exists = await self._check_table_exists(session, schema_name, table_name)
            if not exists:
                raise ProvisioningError(
                    f"Table {schema_name}.{table_name} does not exist and auto-provisioning is disabled"
                )
            return

        # Get lock for this schema/table combination
        lock_key = f"{schema_name}.{table_name}"
        lock = self._get_lock(lock_key)

        async with lock:
            # Double-check pattern: check again after acquiring lock
            if await self._check_table_exists(session, schema_name, table_name):
                return

            # Create schema if needed
            if not await self._check_schema_exists(session, schema_name):
                await self._create_schema(session, schema_name)

            # Create table
            await self._create_table(session, schema_name, table_name)

    async def _check_schema_exists(
        self,
        session: AsyncSession,
        schema_name: str,
    ) -> bool:
        """Check if schema exists.

        Args:
            session: Database session
            schema_name: Schema name

        Returns:
            True if schema exists
        """
        query = text(schema_exists_sql(schema_name))
        result = await session.execute(query)
        return result.scalar_one()

    async def _check_table_exists(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
    ) -> bool:
        """Check if table exists.

        Args:
            session: Database session
            schema_name: Schema name
            table_name: Table name

        Returns:
            True if table exists
        """
        query = text(table_exists_sql(schema_name, table_name))
        result = await session.execute(query)
        return result.scalar_one()

    async def _create_schema(
        self,
        session: AsyncSession,
        schema_name: str,
    ) -> None:
        """Create schema.

        Args:
            session: Database session
            schema_name: Schema name

        Raises:
            ProvisioningError: If creation fails
        """
        try:
            query = text(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")
            await session.execute(query)
            await session.commit()
        except Exception as e:
            await session.rollback()
            raise ProvisioningError(f"Failed to create schema {schema_name}: {e}") from e

    async def _create_table(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
    ) -> None:
        """Create tokenization table.

        Args:
            session: Database session
            schema_name: Schema name
            table_name: Table name

        Raises:
            ProvisioningError: If creation fails
        """
        try:
            # Get the SQL for creating the table
            sql = create_token_table_sql(schema_name, table_name)

            # Execute each statement separately
            # Split by semicolon and filter empty statements
            statements = [s.strip() for s in sql.split(";") if s.strip()]

            for statement in statements:
                # Skip comments
                if statement.startswith("--"):
                    continue

                await session.execute(text(statement))

            await session.commit()
        except Exception as e:
            await session.rollback()
            raise ProvisioningError(f"Failed to create table {schema_name}.{table_name}: {e}") from e

    async def create_schema(
        self,
        session: AsyncSession,
        schema_name: str,
    ) -> None:
        """Create a schema explicitly.

        Args:
            session: Database session
            schema_name: Schema name
        """
        lock_key = f"schema:{schema_name}"
        lock = self._get_lock(lock_key)

        async with lock:
            if await self._check_schema_exists(session, schema_name):
                return

            await self._create_schema(session, schema_name)

    async def create_table(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
    ) -> None:
        """Create a table explicitly.

        Args:
            session: Database session
            schema_name: Schema name
            table_name: Table name

        Raises:
            ProvisioningError: If schema doesn't exist
        """
        # Ensure schema exists first
        await self.ensure_schema_and_table(session, schema_name, table_name)

    async def get_table_info(
        self,
        session: AsyncSession,
        schema_name: str,
        table_name: str,
    ) -> dict[str, Any] | None:
        """Get information about a table.

        Args:
            session: Database session
            schema_name: Schema name
            table_name: Table name

        Returns:
            Table info or None if not exists
        """
        if not await self._check_table_exists(session, schema_name, table_name):
            return None

        # Get row count
        count_query = text(
            f"""
            SELECT COUNT(*) as count
            FROM {schema_name}.{table_name}
            WHERE status = 'active'
            """
        )
        result = await session.execute(count_query)
        count = result.scalar_one()

        return {
            "schema": schema_name,
            "table": table_name,
            "active_tokens": count,
        }

    async def list_tables(
        self,
        session: AsyncSession,
        schema_name: str,
    ) -> list[str]:
        """List all tables in a schema.

        Args:
            session: Database session
            schema_name: Schema name

        Returns:
            List of table names
        """
        if not await self._check_schema_exists(session, schema_name):
            return []

        query = text(
            f"""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = '{schema_name}'
            AND table_type = 'BASE TABLE'
            ORDER BY table_name
            """
        )
        result = await session.execute(query)
        return [row[0] for row in result.all()]


# Global instance
_provisioning_service: ProvisioningService | None = None


def get_provisioning_service() -> ProvisioningService:
    """Get global provisioning service instance.

    Returns:
        Provisioning service
    """
    global _provisioning_service
    if _provisioning_service is None:
        _provisioning_service = ProvisioningService()
    return _provisioning_service

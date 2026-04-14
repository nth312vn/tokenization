"""Tokenization data model (dynamic schema/table)."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import BYTEA, JSONB
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Mapped, mapped_column

from tokenization.models.base import Base


class TokenData(Base):
    """Token data model.

    This is a template class for dynamic tokenization tables.
    Each domain version gets its own table with this structure.
    """

    __tablename__ = "token_data_template"  # Not actually created

    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    encrypted_data: Mapped[bytes] = mapped_column(BYTEA, nullable=False)
    encrypted_dek: Mapped[bytes] = mapped_column(BYTEA, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, default=1)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
    )
    metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (
        CheckConstraint("status IN ('active', 'expired', 'revoked')", name="ck_token_status"),
    )

    @classmethod
    def get_table_name(cls, domain_slug: str, version: str) -> str:
        """Get the table name for a domain version.

        Args:
            domain_slug: The domain slug
            version: The version string (e.g., 'v1', 'v2')

        Returns:
            The table name
        """
        return f"{domain_slug}_{version}"

    @classmethod
    def get_schema_name(cls, system_slug: str) -> str:
        """Get the schema name for a system.

        Args:
            system_slug: The system slug

        Returns:
            The schema name
        """
        return system_slug

    @classmethod
    def get_full_table_name(cls, system_slug: str, domain_slug: str, version: str) -> str:
        """Get the full qualified table name.

        Args:
            system_slug: The system slug
            domain_slug: The domain slug
            version: The version string

        Returns:
            The full table name (schema.table)
        """
        return f"{system_slug}.{domain_slug}_{version}"


def create_token_table_sql(
    schema_name: str,
    table_name: str,
) -> str:
    """Generate SQL to create a tokenization table.

    Args:
        schema_name: The schema name
        table_name: The table name

    Returns:
        The SQL statement
    """
    return f"""
-- Create schema if not exists
CREATE SCHEMA IF NOT EXISTS {schema_name};

-- Create table
CREATE TABLE IF NOT EXISTS {schema_name}.{table_name} (
    id BIGSERIAL PRIMARY KEY,
    token VARCHAR(64) UNIQUE NOT NULL,
    encrypted_data BYTEA NOT NULL,
    encrypted_dek BYTEA NOT NULL,
    key_version INTEGER DEFAULT 1 NOT NULL,
    checksum VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    expires_at TIMESTAMP WITH TIME ZONE,
    status VARCHAR(20) DEFAULT 'active' NOT NULL,
    metadata JSONB DEFAULT '{{}}'::jsonb,

    CONSTRAINT ck_{table_name}_status
        CHECK (status IN ('active', 'expired', 'revoked'))
);

-- Create indexes
CREATE UNIQUE INDEX IF NOT EXISTS idx_{table_name}_token
    ON {schema_name}.{table_name}(token);

CREATE INDEX IF NOT EXISTS idx_{table_name}_created_at
    ON {schema_name}.{table_name}(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_{table_name}_status
    ON {schema_name}.{table_name}(status);

CREATE INDEX IF NOT EXISTS idx_{table_name}_expires_at
    ON {schema_name}.{table_name}(expires_at)
    WHERE expires_at IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_{table_name}_active_tokens
    ON {schema_name}.{table_name}(token)
    WHERE status = 'active';

-- Add comment
COMMENT ON TABLE {schema_name}.{table_name} IS 'Tokenization data table';
"""


def table_exists_sql(
    schema_name: str,
    table_name: str,
) -> str:
    """Generate SQL to check if a table exists.

    Args:
        schema_name: The schema name
        table_name: The table name

    Returns:
        The SQL query
    """
    return f"""
SELECT EXISTS (
    SELECT 1
    FROM information_schema.tables
    WHERE table_schema = '{schema_name}'
    AND table_name = '{table_name}'
);
"""


def schema_exists_sql(
    schema_name: str,
) -> str:
    """Generate SQL to check if a schema exists.

    Args:
        schema_name: The schema name

    Returns:
        The SQL query
    """
    return f"""
SELECT EXISTS (
    SELECT 1
    FROM information_schema.schemata
    WHERE schema_name = '{schema_name}'
);
"""

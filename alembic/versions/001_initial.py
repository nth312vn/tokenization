"""Initial migration for tokenization system.

Revision ID: 001_initial
Create Date: 2024-01-15 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create initial schema."""

    # Enums
    user_status = sa.enum("active", "inactive", "locked", "deleted", name="user_status")
    permission_status = sa.enum("active", "expired", "revoked", name="permission_status")
    operation_type = sa.enum(
        "tokenize", "detokenize", "create_system", "create_domain",
        "create_user", "set_permission", "rotate_key", "create_schema",
        "create_table", "admin_action", name="operation_type",
    )
    auth_status = sa.enum("allowed", "denied", name="auth_status")
    request_status = sa.enum("success", "failed", "partial", name="request_status")
    system_status = sa.enum("active", "inactive", "archived", name="system_status")
    domain_status = sa.enum("active", "inactive", "archived", name="domain_status")
    resource_type = sa.enum("system", "domain", "admin", name="resource_type")
    permission_action = sa.enum(
        "tokenize", "detokenize", "create", "read", "update", "delete", "admin",
        name="permission_action",
    )

    # Create enums
    user_status.create(op.get_bind())
    permission_status.create(op.get_bind())
    operation_type.create(op.get_bind())
    auth_status.create(op.get_bind())
    request_status.create(op.get_bind())
    system_status.create(op.get_bind())
    domain_status.create(op.get_bind())
    resource_type.create(op.get_bind())
    permission_action.create(op.get_bind())

    # users table
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("salt", sa.String(length=100), nullable=False),
        sa.Column("status", user_status, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("idx_users_username", "users", ["username"])
    op.create_index("idx_users_email", "users", ["email"])
    op.create_index("idx_users_status", "users", ["status"])

    # roles table
    op.create_table(
        "roles",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system_role", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("idx_roles_name", "roles", ["name"])

    # permissions table
    op.create_table(
        "permissions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("resource_type", resource_type, nullable=False),
        sa.Column("action", permission_action, nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("resource_type", "action", name="uq_permissions_resource_action"),
    )
    op.create_index("idx_permissions_resource_action", "permissions", ["resource_type", "action"])

    # role_permissions table
    op.create_table(
        "role_permissions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column("permission_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_id"], ["permissions.id"], name=op.f("role_permissions_permission_id_fkey"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("role_permissions_role_id_fkey"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permissions"),
    )
    op.create_index("idx_role_permissions_role", "role_permissions", ["role_id"])

    # user_roles table
    op.create_table(
        "user_roles",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column("granted_by", sa.BigInteger(), nullable=True),
        sa.Column("granted_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("status", permission_status, nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("user_roles_role_id_fkey"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("user_roles_user_id_fkey"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], name=op.f("user_roles_granted_by_fkey")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "role_id", name="uq_user_roles"),
    )
    op.create_index("idx_user_roles_user", "user_roles", ["user_id"])
    op.create_index("idx_user_roles_role", "user_roles", ["role_id"])
    op.create_index("idx_user_roles_status", "user_roles", ["status"])

    # systems table
    op.create_table(
        "systems",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("schema_name", sa.String(length=100), nullable=False),
        sa.Column("status", system_status, nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("systems_created_by_fkey")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("schema_name"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("idx_systems_name", "systems", ["name"])
    op.create_index("idx_systems_slug", "systems", ["slug"])
    op.create_index("idx_systems_schema", "systems", ["schema_name"])
    op.create_index("idx_systems_status", "systems", ["status"])

    # domains table
    op.create_table(
        "domains",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("system_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("current_version", sa.String(length=50), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column("status", domain_status, nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("domains_created_by_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["system_id"], ["systems.id"], name=op.f("domains_system_id_fkey"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("system_id", "name", name="uq_domains_system_name"),
        sa.UniqueConstraint("system_id", "slug", name="uq_domains_system_slug"),
    )
    op.create_index("idx_domains_system", "domains", ["system_id"])
    op.create_index("idx_domains_name", "domains", ["name"])
    op.create_index("idx_domains_status", "domains", ["status"])
    op.create_index("idx_domains_system_slug", "domains", ["system_id", "slug"])

    # domain_versions table
    op.create_table(
        "domain_versions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("domain_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("table_name", sa.String(length=100), nullable=False),
        sa.Column("status", sa.Enum("active", "deprecated", "archived", name="version_status"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("domain_versions_created_by_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["domain_id"], ["domains.id"], name=op.f("domain_versions_domain_id_fkey"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("domain_id", "version", name="uq_domain_versions"),
    )
    op.create_index("idx_domain_versions_domain", "domain_versions", ["domain_id"])
    op.create_index("idx_domain_versions_table", "domain_versions", ["table_name"])

    # user_permissions table
    op.create_table(
        "user_permissions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("system_id", sa.BigInteger(), nullable=True),
        sa.Column("domain_id", sa.BigInteger(), nullable=True),
        sa.Column("permission_id", sa.BigInteger(), nullable=False),
        sa.Column("granted_by", sa.BigInteger(), nullable=True),
        sa.Column("granted_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("status", permission_status, nullable=False),
        sa.CheckConstraint(
            "(system_id IS NOT NULL OR domain_id IS NOT NULL)", name="ck_user_permissions_scope"
        ),
        sa.ForeignKeyConstraint(
            ["domain_id"], ["domains.id"], name=op.f("user_permissions_domain_id_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"], ["permissions.id"], name=op.f("user_permissions_permission_id_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["system_id"], ["systems.id"], name=op.f("user_permissions_system_id_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("user_permissions_user_id_fkey"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], name=op.f("user_permissions_granted_by_fkey")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_user_permissions_user", "user_permissions", ["user_id"])
    op.create_index("idx_user_permissions_system", "user_permissions", ["system_id"])
    op.create_index("idx_user_permissions_domain", "user_permissions", ["domain_id"])
    op.create_index("idx_user_permissions_permission", "user_permissions", ["permission_id"])
    op.create_index("idx_user_permissions_status", "user_permissions", ["status"])
    # Partial index for active permissions
    op.execute(
        "CREATE INDEX idx_user_permissions_active ON user_permissions(user_id, system_id, domain_id, permission_id) "
        "WHERE status = 'active' AND (expires_at IS NULL OR expires_at > NOW())"
    )

    # audit_logs table
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("request_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("auth_status", auth_status, nullable=False),
        sa.Column("status", request_status, nullable=False),
        sa.Column("operation_type", operation_type, nullable=False),
        sa.Column("system_id", sa.BigInteger(), nullable=True),
        sa.Column("domain_id", sa.BigInteger(), nullable=True),
        sa.Column("version", sa.String(length=50), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("request_id", postgresql.UUID(), nullable=True),
        sa.Column("request_metadata", postgresql.JSONB(), nullable=True),
        sa.Column("response_metadata", postgresql.JSONB(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("trace_id", postgresql.UUID(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["domain_id"], ["domains.id"], name=op.f("audit_logs_domain_id_fkey")),
        sa.ForeignKeyConstraint(["system_id"], ["systems.id"], name=op.f("audit_logs_system_id_fkey")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("audit_logs_user_id_fkey")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_audit_logs_user", "audit_logs", ["user_id"])
    op.create_index("idx_audit_logs_system", "audit_logs", ["system_id"])
    op.create_index("idx_audit_logs_domain", "audit_logs", ["domain_id"])
    op.create_index("idx_audit_logs_operation_type", "audit_logs", ["operation_type"])
    op.create_index("idx_audit_logs_request_time", "audit_logs", ["request_time"])
    op.create_index("idx_audit_logs_auth_status", "audit_logs", ["auth_status"])
    op.create_index("idx_audit_logs_status", "audit_logs", ["status"])
    op.create_index("idx_audit_logs_trace_id", "audit_logs", ["trace_id"])
    op.create_index("idx_audit_logs_dashboard", "audit_logs", ["system_id", "domain_id", "request_time"])

    # system_configurations table
    op.create_table(
        "system_configurations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_secret", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )

    # api_keys table
    op.create_table(
        "api_keys",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("key_hash", sa.String(length=255), nullable=False),
        sa.Column("key_prefix", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=True),
        sa.Column("scopes", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("status", sa.Enum("active", "revoked", "expired", name="api_key_status"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("api_keys_created_by_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("api_keys_user_id_fkey"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_api_keys_user", "api_keys", ["user_id"])
    op.create_index("idx_api_keys_hash", "api_keys", ["key_hash"])
    op.create_index("idx_api_keys_prefix", "api_keys", ["key_prefix"])
    op.create_index("idx_api_keys_status", "api_keys", ["status"])

    # Seed default permissions
    op.execute(
        """
        INSERT INTO permissions (name, resource_type, action, description) VALUES
        ('system.tokenize', 'system', 'tokenize', 'Tokenize data in a system'),
        ('system.detokenize', 'system', 'detokenize', 'Detokenize data in a system'),
        ('system.create', 'system', 'create', 'Create a new system'),
        ('system.read', 'system', 'read', 'Read system information'),
        ('system.update', 'system', 'update', 'Update system configuration'),
        ('system.delete', 'system', 'delete', 'Delete a system'),
        ('domain.tokenize', 'domain', 'tokenize', 'Tokenize data in a domain'),
        ('domain.detokenize', 'domain', 'detokenize', 'Detokenize data in a domain'),
        ('domain.create', 'domain', 'create', 'Create a new domain'),
        ('domain.read', 'domain', 'read', 'Read domain information'),
        ('domain.update', 'domain', 'update', 'Update domain configuration'),
        ('domain.delete', 'domain', 'delete', 'Delete a domain'),
        ('admin.user', 'admin', 'admin', 'Manage users'),
        ('admin.permission', 'admin', 'admin', 'Manage permissions'),
        ('admin.audit', 'admin', 'admin', 'View audit logs'),
        ('admin.config', 'admin', 'admin', 'Manage system configuration'),
        ('admin.key_rotate', 'admin', 'admin', 'Rotate encryption keys');
        """
    )

    # Seed default admin user
    import hashlib

    password = "admin123"
    salt = "default_salt"
    password_hash = hashlib.sha256((password + salt).encode()).hexdigest()

    op.execute(
        f"""
        INSERT INTO users (username, email, password_hash, salt, status)
        VALUES ('admin', 'admin@local', '{password_hash}', '{salt}', 'active');
        """
    )

    # Seed system configurations
    op.execute(
        """
        INSERT INTO system_configurations (key, value, description, is_secret) VALUES
        ('vault.transit.engine', '{"path": "transit", "mount": "transit"}', 'Vault Transit engine configuration', false),
        ('vault.transit.key_name', '{"name": "tokenization-dek"}', 'Vault key name for DEK encryption', false),
        ('token.length', '{"value": 36}', 'Default token length', false),
        ('token.prefix', '{"value": "tok_"}', 'Token prefix', false),
        ('audit.retention_days', '{"value": 2555}', 'Audit log retention in days', false),
        ('provisioning.auto_create', '{"enabled": true}', 'Auto-create schema/table', false);
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Drop tables in reverse order
    op.drop_table("api_keys")
    op.drop_table("system_configurations")
    op.drop_table("audit_logs")
    op.drop_table("user_permissions")
    op.drop_table("domain_versions")
    op.drop_table("domains")
    op.drop_table("systems")
    op.drop_table("user_roles")
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
    op.drop_table("users")

    # Drop enums
    op.execute("DROP TYPE IF EXISTS api_key_status")
    op.execute("DROP TYPE IF EXISTS version_status")
    op.execute("DROP TYPE IF EXISTS permission_action")
    op.execute("DROP TYPE IF EXISTS resource_type")
    op.execute("DROP TYPE IF EXISTS domain_status")
    op.execute("DROP TYPE IF EXISTS system_status")
    op.execute("DROP TYPE IF EXISTS request_status")
    op.execute("DROP TYPE IF EXISTS auth_status")
    op.execute("DROP TYPE IF EXISTS operation_type")
    op.execute("DROP TYPE IF EXISTS permission_status")
    op.execute("DROP TYPE IF EXISTS user_status")

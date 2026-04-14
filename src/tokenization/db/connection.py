"""Database connection and session management."""

from contextlib import contextmanager
from typing import AsyncIterator, Iterator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool, QueuePool

from tokenization.core.config import get_settings


class DatabaseManager:
    """Database connection manager."""

    def __init__(
        self,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str,
        pool_size: int = 20,
        max_overflow: int = 10,
        pool_timeout: int = 30,
        pool_recycle: int = 3600,
        echo: bool = False,
    ) -> None:
        """Initialize database manager.

        Args:
            host: Database host
            port: Database port
            database: Database name
            username: Database username
            password: Database password
            pool_size: Connection pool size
            max_overflow: Max overflow connections
            pool_timeout: Pool timeout in seconds
            pool_recycle: Recycle connections after this many seconds
            echo: Echo SQL statements
        """
        self.host = host
        self.port = port
        self.database = database
        self.username = username
        self.password = password

        # Build connection URL
        self.url = self._build_url()

        # Create engine
        self.engine = create_async_engine(
            self.url,
            poolclass=QueuePool if pool_size > 0 else NullPool,
            pool_size=pool_size if pool_size > 0 else None,
            max_overflow=max_overflow if pool_size > 0 else None,
            pool_timeout=pool_timeout,
            pool_recycle=pool_recycle,
            pool_pre_ping=True,
            echo=echo,
        )

        # Create session factory
        self.session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    def _build_url(self) -> str:
        """Build database connection URL.

        Returns:
            The connection URL
        """
        return (
            f"postgresql+asyncpg://{self.username}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )

    async def connect(self) -> None:
        """Connect to the database."""
        # Test connection
        async with self.engine.connect() as conn:
            await conn.execute("SELECT 1")

    async def disconnect(self) -> None:
        """Disconnect from the database."""
        await self.engine.dispose()

    @contextmanager
    def session(self) -> Iterator[AsyncSession]:
        """Get a database session (sync context manager).

        Returns:
            Database session
        """
        session = self.session_factory()
        try:
            yield session
        finally:
            # Session will be closed by the async context manager
            pass

    async def get_session(self) -> AsyncIterator[AsyncSession]:
        """Get a database session (async context manager).

        Yields:
            Database session
        """
        async with self.session_factory() as session:
            yield session

    async def health_check(self) -> bool:
        """Check database health.

        Returns:
            True if healthy
        """
        try:
            async with self.engine.connect() as conn:
                await conn.execute("SELECT 1")
            return True
        except Exception:
            return False


class AdminDatabaseManager(DatabaseManager):
    """Admin database manager."""

    pass


class TokenizationDatabaseManager(DatabaseManager):
    """Tokenization database manager."""

    pass


# Global instances
_admin_db: AdminDatabaseManager | None = None
_token_db: TokenizationDatabaseManager | None = None
_admin_db_replica: AdminDatabaseManager | None = None
_token_db_replica: TokenizationDatabaseManager | None = None


async def get_admin_db() -> AsyncIterator[AsyncSession]:
    """Get admin database session.

    Yields:
        Admin database session
    """
    global _admin_db
    if _admin_db is None:
        settings = get_settings()
        config = settings.get_admin_db_config()
        _admin_db = AdminDatabaseManager(
            host=config.host,
            port=config.port,
            database=config.database,
            username=config.username,
            password=config.password,
            pool_size=config.pool_size,
            max_overflow=config.max_overflow,
            pool_timeout=config.pool_timeout,
            pool_recycle=config.pool_recycle,
        )
        await _admin_db.connect()

    async with _admin_db.get_session() as session:
        yield session


async def get_token_db() -> AsyncIterator[AsyncSession]:
    """Get tokenization database session.

    Yields:
        Tokenization database session
    """
    global _token_db
    if _token_db is None:
        settings = get_settings()
        config = settings.get_token_db_config()
        _token_db = TokenizationDatabaseManager(
            host=config.host,
            port=config.port,
            database=config.database,
            username=config.username,
            password=config.password,
            pool_size=config.pool_size,
            max_overflow=config.max_overflow,
            pool_timeout=config.pool_timeout,
            pool_recycle=config.pool_recycle,
        )
        await _token_db.connect()

    async with _token_db.get_session() as session:
        yield session


async def get_admin_db_replica() -> AsyncIterator[AsyncSession]:
    """Get admin database replica session.

    Yields:
        Admin database replica session
    """
    global _admin_db_replica
    if _admin_db_replica is None:
        settings = get_settings()
        # Try to use replica if configured
        if settings.admin_db_replica_host:
            config = DatabaseConfig(
                host=settings.admin_db_replica_host,
                port=settings.admin_db_replica_port or settings.admin_db_port,
                database=settings.admin_db_database,
                username=settings.admin_db_username,
                password=settings.admin_db_password.get_secret_value(),
            )
            _admin_db_replica = AdminDatabaseManager(
                host=config.host,
                port=config.port,
                database=config.database,
                username=config.username,
                password=config.password,
                pool_size=20,  # Read replicas can have more connections
                max_overflow=10,
            )
            await _admin_db_replica.connect()
        else:
            # Fall back to primary
            return await get_admin_db()

    async with _admin_db_replica.get_session() as session:
        yield session


async def get_token_db_replica() -> AsyncIterator[AsyncSession]:
    """Get tokenization database replica session.

    Yields:
        Tokenization database replica session
    """
    global _token_db_replica
    if _token_db_replica is None:
        settings = get_settings()
        # Try to use replica if configured
        if settings.token_db_replica_host:
            config = DatabaseConfig(
                host=settings.token_db_replica_host,
                port=settings.token_db_replica_port or settings.token_db_port,
                database=settings.token_db_database,
                username=settings.token_db_username,
                password=settings.token_db_password.get_secret_value(),
            )
            _token_db_replica = TokenizationDatabaseManager(
                host=config.host,
                port=config.port,
                database=config.database,
                username=config.username,
                password=config.password,
                pool_size=30,
                max_overflow=10,
            )
            await _token_db_replica.connect()
        else:
            # Fall back to primary (for read-your-writes consistency)
            return await get_token_db()

    async with _token_db_replica.get_session() as session:
        yield session


async def init_databases() -> None:
    """Initialize database connections."""
    settings = get_settings()

    # Admin DB
    admin_config = settings.get_admin_db_config()
    global _admin_db
    _admin_db = AdminDatabaseManager(
        host=admin_config.host,
        port=admin_config.port,
        database=admin_config.database,
        username=admin_config.username,
        password=admin_config.password,
        pool_size=admin_config.pool_size,
        max_overflow=admin_config.max_overflow,
    )
    await _admin_db.connect()

    # Token DB
    token_config = settings.get_token_db_config()
    global _token_db
    _token_db = TokenizationDatabaseManager(
        host=token_config.host,
        port=token_config.port,
        database=token_config.database,
        username=token_config.username,
        password=token_config.password,
        pool_size=token_config.pool_size,
        max_overflow=token_config.max_overflow,
    )
    await _token_db.connect()

    # Replicas (if configured)
    if settings.admin_db_replica_host:
        global _admin_db_replica
        _admin_db_replica = AdminDatabaseManager(
            host=settings.admin_db_replica_host,
            port=settings.admin_db_replica_port or settings.admin_db_port,
            database=settings.admin_db_database,
            username=settings.admin_db_username,
            password=settings.admin_db_password.get_secret_value(),
            pool_size=20,
        )
        await _admin_db_replica.connect()

    if settings.token_db_replica_host:
        global _token_db_replica
        _token_db_replica = TokenizationDatabaseManager(
            host=settings.token_db_replica_host,
            port=settings.token_db_replica_port or settings.token_db_port,
            database=settings.token_db_database,
            username=settings.token_db_username,
            password=settings.token_db_password.get_secret_value(),
            pool_size=30,
        )
        await _token_db_replica.connect()


async def close_databases() -> None:
    """Close database connections."""
    if _admin_db:
        await _admin_db.disconnect()
    if _token_db:
        await _token_db.disconnect()
    if _admin_db_replica:
        await _admin_db_replica.disconnect()
    if _token_db_replica:
        await _token_db_replica.disconnect()

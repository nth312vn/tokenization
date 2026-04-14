"""Cache service for performance optimization."""

import json
from typing import Any

from tokenization.core.config import get_settings


class CacheService:
    """Cache service interface.

    This can be implemented with Redis, memcached, or in-memory cache.
    """

    async def get(self, key: str) -> Any | None:
        """Get value from cache.

        Args:
            key: Cache key

        Returns:
            Cached value or None
        """
        raise NotImplementedError

    async def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
    ) -> None:
        """Set value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl: Time to live in seconds
        """
        raise NotImplementedError

    async def delete(self, key: str) -> None:
        """Delete value from cache.

        Args:
            key: Cache key
        """
        raise NotImplementedError

    async def delete_pattern(self, pattern: str) -> None:
        """Delete keys matching pattern.

        Args:
            pattern: Key pattern (e.g., "user:*")
        """
        raise NotImplementedError

    async def exists(self, key: str) -> bool:
        """Check if key exists.

        Args:
            key: Cache key

        Returns:
            True if key exists
        """
        raise NotImplementedError


class InMemoryCache(CacheService):
    """In-memory cache for development/testing."""

    def __init__(self) -> None:
        """Initialize in-memory cache."""
        self._cache: dict[str, tuple[Any, float | None]] = {}
        self._ttl_store: dict[str, float] = {}

    async def get(self, key: str) -> Any | None:
        """Get value from cache."""
        import time

        if key not in self._cache:
            return None

        value, expiry = self._cache[key]

        if expiry is not None and time.time() > expiry:
            del self._cache[key]
            if key in self._ttl_store:
                del self._ttl_store[key]
            return None

        return value

    async def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
    ) -> None:
        """Set value in cache."""
        import time

        expiry = (time.time() + ttl) if ttl else None
        self._cache[key] = (value, expiry)
        if ttl:
            self._ttl_store[key] = expiry

    async def delete(self, key: str) -> None:
        """Delete value from cache."""
        self._cache.pop(key, None)
        self._ttl_store.pop(key, None)

    async def delete_pattern(self, pattern: str) -> None:
        """Delete keys matching pattern."""
        import fnmatch

        keys_to_delete = [k for k in self._cache if fnmatch.fnmatch(k, pattern)]
        for key in keys_to_delete:
            await self.delete(key)

    async def exists(self, key: str) -> bool:
        """Check if key exists."""
        return key in self._cache

    def clear(self) -> None:
        """Clear all cache entries."""
        self._cache.clear()
        self._ttl_store.clear()


class RedisCache(CacheService):
    """Redis cache implementation."""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: str | None = None,
        default_ttl: int = 60,
        max_connections: int = 50,
    ) -> None:
        """Initialize Redis cache.

        Args:
            host: Redis host
            port: Redis port
            db: Redis database number
            password: Redis password
            default_ttl: Default TTL in seconds
            max_connections: Max connection pool size
        """
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.default_ttl = default_ttl
        self.max_connections = max_connections
        self._pool: Any | None = None

    async def _get_pool(self):
        """Get Redis connection pool."""
        if self._pool is None:
            try:
                import redis.asyncio as aioredis
            except ImportError:
                raise ImportError("redis package required for RedisCache")

            self._pool = aioredis.ConnectionPool(
                host=self.host,
                port=self.port,
                db=self.db,
                password=self.password,
                max_connections=self.max_connections,
                decode_responses=True,
            )
        return self._pool

    async def get_connection(self):
        """Get Redis connection."""
        pool = await self._get_pool()
        try:
            import redis.asyncio as aioredis
            return aioredis.Redis(connection_pool=pool)
        except ImportError:
            raise ImportError("redis package required for RedisCache")

    async def get(self, key: str) -> Any | None:
        """Get value from cache."""
        try:
            conn = await self.get_connection()
            value = await conn.get(key)
            if value is None:
                return None
            return json.loads(value)
        except Exception:
            return None
        finally:
            await conn.close()

    async def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
    ) -> None:
        """Set value in cache."""
        try:
            conn = await self.get_connection()
            serialized = json.dumps(value)
            expiry = ttl if ttl is not None else self.default_ttl
            await conn.setex(key, expiry, serialized)
        finally:
            await conn.close()

    async def delete(self, key: str) -> None:
        """Delete value from cache."""
        try:
            conn = await self.get_connection()
            await conn.delete(key)
        finally:
            await conn.close()

    async def delete_pattern(self, pattern: str) -> None:
        """Delete keys matching pattern."""
        try:
            conn = await self.get_connection()
            keys = []
            async for key in conn.scan_iter(match=pattern):
                keys.append(key)
            if keys:
                await conn.delete(*keys)
        finally:
            await conn.close()

    async def exists(self, key: str) -> bool:
        """Check if key exists."""
        try:
            conn = await self.get_connection()
            return await conn.exists(key) > 0
        finally:
            await conn.close()

    async def close(self) -> None:
        """Close Redis connection pool."""
        if self._pool:
            await self._pool.disconnect()
            self._pool = None


def create_cache_service() -> CacheService:
    """Create cache service based on settings.

    Returns:
        Cache service instance
    """
    settings = get_settings()
    config = settings.get_cache_config()

    if not config.enabled:
        return InMemoryCache()

    if config.host == "localhost" and config.port == 6379:
        # For development, use in-memory cache if Redis is not configured
        try:
            import redis.asyncio as _aioredis  # noqa: F401
            return RedisCache(
                host=config.host,
                port=config.port,
                db=config.db,
                password=config.password,
                default_ttl=config.default_ttl,
                max_connections=config.max_connections,
            )
        except ImportError:
            return InMemoryCache()

    return RedisCache(
        host=config.host,
        port=config.port,
        db=config.db,
        password=config.password,
        default_ttl=config.default_ttl,
        max_connections=config.max_connections,
    )

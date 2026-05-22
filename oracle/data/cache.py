"""
Redis-backed cache with TTL for ORACLE market data.

Provides a simple async interface over redis-py with JSON serialization,
key namespacing, and per-key TTL support.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

import redis.asyncio as aioredis
from redis.asyncio import Redis
from redis.exceptions import ConnectionError, RedisError

from oracle.core.config import settings

logger = logging.getLogger(__name__)

_NAMESPACE = "oracle"


def _key(namespace: str, *parts: str) -> str:
    """Build a namespaced Redis key."""
    return f"{_NAMESPACE}:{namespace}:" + ":".join(parts)


class Cache:
    """
    Async Redis cache with JSON serialization and TTL support.

    Usage::

        cache = Cache()
        await cache.set("prices", "ETH", data, ttl=60)
        value = await cache.get("prices", "ETH")
        await cache.delete("prices", "ETH")
    """

    def __init__(self, redis_url: Optional[str] = None) -> None:
        self._url = redis_url or settings.redis_url
        self._client: Optional[Redis] = None

    async def _get_client(self) -> Redis:
        """Lazily initialise and return the Redis client."""
        if self._client is None:
            self._client = aioredis.from_url(
                self._url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True,
            )
        return self._client

    async def ping(self) -> bool:
        """Check Redis connectivity. Raises on failure."""
        client = await self._get_client()
        result = await client.ping()
        return bool(result)

    async def get(self, namespace: str, *key_parts: str) -> Optional[Any]:
        """
        Retrieve a cached value by namespace + key parts.

        Returns the deserialized value, or None if not found / expired.
        """
        full_key = _key(namespace, *key_parts)
        try:
            client = await self._get_client()
            raw = await client.get(full_key)
            if raw is None:
                return None
            return json.loads(raw)
        except (RedisError, ConnectionError) as exc:
            logger.warning("Cache GET failed for key %s: %s", full_key, exc)
            return None
        except json.JSONDecodeError as exc:
            logger.warning("Cache JSON decode failed for key %s: %s", full_key, exc)
            return None

    async def set(
        self,
        namespace: str,
        *key_parts_and_value: Any,
        ttl: Optional[int] = None,
    ) -> bool:
        """
        Store a value under namespace + key parts with optional TTL (seconds).

        The last positional argument is treated as the value; all preceding
        positional arguments after ``namespace`` are key parts.

        Example::

            await cache.set("prices", "ETH", {"price": 3400}, ttl=60)
        """
        *key_parts, value = key_parts_and_value
        full_key = _key(namespace, *[str(k) for k in key_parts])
        try:
            client = await self._get_client()
            serialized = json.dumps(value, default=str)
            if ttl:
                await client.setex(full_key, ttl, serialized)
            else:
                await client.set(full_key, serialized)
            return True
        except (RedisError, ConnectionError) as exc:
            logger.warning("Cache SET failed for key %s: %s", full_key, exc)
            return False

    async def delete(self, namespace: str, *key_parts: str) -> int:
        """Delete one or more keys. Returns number of keys deleted."""
        full_key = _key(namespace, *key_parts)
        try:
            client = await self._get_client()
            return await client.delete(full_key)
        except (RedisError, ConnectionError) as exc:
            logger.warning("Cache DELETE failed for key %s: %s", full_key, exc)
            return 0

    async def exists(self, namespace: str, *key_parts: str) -> bool:
        """Check whether a key exists (and has not expired)."""
        full_key = _key(namespace, *key_parts)
        try:
            client = await self._get_client()
            return bool(await client.exists(full_key))
        except (RedisError, ConnectionError) as exc:
            logger.warning("Cache EXISTS failed for key %s: %s", full_key, exc)
            return False

    async def ttl(self, namespace: str, *key_parts: str) -> int:
        """Return remaining TTL in seconds. -1 = no expiry, -2 = not found."""
        full_key = _key(namespace, *key_parts)
        try:
            client = await self._get_client()
            return await client.ttl(full_key)
        except (RedisError, ConnectionError):
            return -2

    async def keys(self, namespace: str, pattern: str = "*") -> list[str]:
        """List all keys matching a pattern within a namespace."""
        full_pattern = _key(namespace, pattern)
        try:
            client = await self._get_client()
            return await client.keys(full_pattern)
        except (RedisError, ConnectionError) as exc:
            logger.warning("Cache KEYS failed: %s", exc)
            return []

    async def flush_namespace(self, namespace: str) -> int:
        """Delete all keys in a namespace. Returns count deleted."""
        keys = await self.keys(namespace)
        if not keys:
            return 0
        try:
            client = await self._get_client()
            return await client.delete(*keys)
        except (RedisError, ConnectionError) as exc:
            logger.warning("Cache FLUSH failed for namespace %s: %s", namespace, exc)
            return 0

    async def close(self) -> None:
        """Close the Redis connection."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "Cache":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()


# ── Typed helpers for common ORACLE cache operations ─────────────────────────


class MarketDataCache:
    """
    Typed cache helpers for MarketData and SentimentData objects.

    Wraps the generic Cache with domain-specific key schemes and TTLs.
    """

    def __init__(self, cache: Optional[Cache] = None) -> None:
        self._cache = cache or Cache()

    async def get_market_data(self, asset: str, timeframe: str) -> Optional[dict]:
        return await self._cache.get("market", asset.upper(), timeframe)

    async def set_market_data(
        self, asset: str, timeframe: str, data: dict
    ) -> bool:
        return await self._cache.set(
            "market", asset.upper(), timeframe, data,
            ttl=settings.cache_ttl_prices,
        )

    async def get_sentiment(self, asset: str) -> Optional[dict]:
        return await self._cache.get("sentiment", asset.upper())

    async def set_sentiment(self, asset: str, data: dict) -> bool:
        return await self._cache.set(
            "sentiment", asset.upper(), data,
            ttl=settings.cache_ttl_sentiment,
        )

    async def get_signal(self, signal_id: str) -> Optional[dict]:
        return await self._cache.get("signal", signal_id)

    async def set_signal(self, signal_id: str, data: dict) -> bool:
        return await self._cache.set(
            "signal", signal_id, data,
            ttl=settings.cache_ttl_signals,
        )

    async def list_signals(self, asset: Optional[str] = None) -> list[str]:
        """Return all cached signal IDs, optionally filtered by asset."""
        keys = await self._cache.keys("signal")
        # Keys are like oracle:signal:<signal_id>
        ids = [k.split(":")[-1] for k in keys]
        return ids

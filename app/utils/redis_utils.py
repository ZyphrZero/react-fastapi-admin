"""Optional async Redis client wrapper with JSON serialization, key prefixes, and lazy SDK import."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional
from weakref import WeakKeyDictionary

from loguru import logger
import orjson

from app.settings import settings

MAX_REDIS_DESERIALIZE_BYTES = 16 * 1024 * 1024


def _dumps_cache_value(value: Any) -> str:
    return orjson.dumps(value, option=orjson.OPT_NON_STR_KEYS).decode("utf-8")


def _loads_cache_value(value: Any) -> Any:
    if not isinstance(value, (str, bytes)):
        return value
    raw_len = len(value.encode("utf-8")) if isinstance(value, str) else len(value)
    if raw_len > MAX_REDIS_DESERIALIZE_BYTES:
        logger.warning(f"Redis 缓存载荷超过反序列化上限 ({raw_len} bytes)，拒绝解析")
        return None
    try:
        return orjson.loads(value)
    except (orjson.JSONDecodeError, ValueError, TypeError):
        return value


def _import_aioredis():
    try:
        from redis import asyncio as aioredis
    except ImportError as exc:
        raise RuntimeError(
            'Redis 支持未安装，请先安装可选依赖: uv sync --extra redis 或 pip install ".[redis]"'
        ) from exc
    return aioredis


class CustomRedisClient:
    """Async Redis client with lazy connection, key prefixing, and automatic JSON serialization."""

    def __init__(self, config: dict):
        self.host = config.get("host", "localhost")
        self.port = config.get("port", 6379)
        self.db = config.get("db", 0)
        self.password = config.get("password", "")
        self.ssl = bool(config.get("ssl", False))
        self.prefix = config.get("prefix", "")
        self._redis: Any = None
        self._connect_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()

    def _get_connect_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._connect_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._connect_locks[loop] = lock
        return lock

    async def connect(self) -> None:
        """Connect to Redis under an async lock so concurrent callers never leak duplicate pools."""
        if self._redis is not None:
            return

        async with self._get_connect_lock():
            if self._redis is not None:
                return

            aioredis = _import_aioredis()
            client = aioredis.Redis(
                host=self.host,
                port=self.port,
                db=self.db,
                password=self.password if self.password else None,
                ssl=self.ssl,
                decode_responses=True,
                encoding="utf-8",
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            try:
                await client.ping()
            except Exception as exc:
                try:
                    await client.aclose()
                except Exception:
                    pass
                logger.error(f"Redis 连接失败: {exc}")
                raise

            self._redis = client
            logger.info(f"Redis 连接成功: {self.host}:{self.port}/{self.db}")

    async def close(self) -> None:
        """Close the underlying Redis connection pool."""
        if self._redis is not None:
            client = self._redis
            self._redis = None
            await client.aclose()
            logger.info("Redis 连接已关闭")

    def _normalized_prefix(self) -> str:
        return self.prefix.rstrip(":")

    def _get_key(self, key: str) -> str:
        """Attach the configured key prefix without producing duplicate colons."""
        prefix = self._normalized_prefix()
        if prefix:
            return f"{prefix}:{key}"
        return key

    async def set(self, key: str, value: Any, expire: Optional[int] = None, serialize: bool = True) -> bool:
        if self._redis is None:
            await self.connect()

        try:
            full_key = self._get_key(key)
            if serialize and not isinstance(value, (str, bytes)):
                value = _dumps_cache_value(value)

            if expire:
                await self._redis.setex(full_key, expire, value)
            else:
                await self._redis.set(full_key, value)
            return True
        except Exception as exc:
            logger.error(f"Redis SET 操作失败: key={key}, error={exc}")
            return False

    async def set_nx(self, key: str, value: Any, expire: Optional[int] = None, serialize: bool = True) -> bool:
        if self._redis is None:
            await self.connect()

        try:
            full_key = self._get_key(key)
            if serialize and not isinstance(value, (str, bytes)):
                value = _dumps_cache_value(value)

            if expire:
                result = await self._redis.set(full_key, value, nx=True, ex=expire)
            else:
                result = await self._redis.set(full_key, value, nx=True)
            return bool(result)
        except Exception as exc:
            logger.error(f"Redis SETNX 操作失败: key={key}, error={exc}")
            return False

    async def eval_script(self, script: str, keys: List[str], args: Optional[List[Any]] = None) -> Any:
        if self._redis is None:
            await self.connect()

        try:
            full_keys = [self._get_key(key) for key in keys]
            return await self._redis.eval(script, len(full_keys), *full_keys, *(args or []))
        except Exception as exc:
            logger.error(f"Redis EVAL 操作失败: script={script[:60]}..., error={exc}")
            return None

    async def get(self, key: str, default: Any = None, deserialize: bool = True) -> Any:
        if self._redis is None:
            await self.connect()

        try:
            full_key = self._get_key(key)
            value = await self._redis.get(full_key)
            if value is None:
                return default
            if deserialize:
                return _loads_cache_value(value)
            return value
        except Exception as exc:
            logger.error(f"Redis GET 操作失败: key={key}, error={exc}")
            return default

    async def get_raw(self, key: str, default: Any = None) -> Any:
        """Return the raw string value from Redis without JSON auto-deserialization."""
        return await self.get(key, default=default, deserialize=False)

    async def delete(self, *keys: str) -> int:
        if self._redis is None:
            await self.connect()

        try:
            full_keys = [self._get_key(key) for key in keys]
            return await self._redis.delete(*full_keys)
        except Exception as exc:
            logger.error(f"Redis DELETE 操作失败: keys={keys}, error={exc}")
            return 0

    async def exists(self, *keys: str) -> int:
        if self._redis is None:
            await self.connect()

        try:
            full_keys = [self._get_key(key) for key in keys]
            return await self._redis.exists(*full_keys)
        except Exception as exc:
            logger.error(f"Redis EXISTS 操作失败: keys={keys}, error={exc}")
            return 0

    async def expire(self, key: str, seconds: int) -> bool:
        if self._redis is None:
            await self.connect()

        try:
            return bool(await self._redis.expire(self._get_key(key), seconds))
        except Exception as exc:
            logger.error(f"Redis EXPIRE 操作失败: key={key}, error={exc}")
            return False

    async def ttl(self, key: str) -> int:
        if self._redis is None:
            await self.connect()

        try:
            return await self._redis.ttl(self._get_key(key))
        except Exception as exc:
            logger.error(f"Redis TTL 操作失败: key={key}, error={exc}")
            return -2

    async def incr(self, key: str, amount: int = 1) -> int:
        if self._redis is None:
            await self.connect()

        try:
            full_key = self._get_key(key)
            if amount == 1:
                return await self._redis.incr(full_key)
            return await self._redis.incrby(full_key, amount)
        except Exception as exc:
            logger.error(f"Redis INCR 操作失败: key={key}, error={exc}")
            return 0

    async def decr(self, key: str, amount: int = 1) -> int:
        if self._redis is None:
            await self.connect()

        try:
            full_key = self._get_key(key)
            if amount == 1:
                return await self._redis.decr(full_key)
            return await self._redis.decrby(full_key, amount)
        except Exception as exc:
            logger.error(f"Redis DECR 操作失败: key={key}, error={exc}")
            return 0

    async def hset(
        self,
        name: str,
        key: Optional[str] = None,
        value: Optional[Any] = None,
        mapping: Optional[Dict[str, Any]] = None,
        serialize: bool = True,
    ) -> int:
        if self._redis is None:
            await self.connect()

        try:
            full_name = self._get_key(name)
            if mapping:
                prepared = (
                    {
                        k: _dumps_cache_value(v) if not isinstance(v, (str, bytes)) else v
                        for k, v in mapping.items()
                    }
                    if serialize
                    else mapping
                )
                return await self._redis.hset(full_name, mapping=prepared)
            if key is not None and value is not None:
                if serialize and not isinstance(value, (str, bytes)):
                    value = _dumps_cache_value(value)
                return await self._redis.hset(full_name, key, value)
            raise ValueError("必须提供 key 和 value 或 mapping 参数")
        except Exception as exc:
            logger.error(f"Redis HSET 操作失败: name={name}, error={exc}")
            return 0

    async def hget(self, name: str, key: str, default: Any = None, deserialize: bool = True) -> Any:
        if self._redis is None:
            await self.connect()

        try:
            value = await self._redis.hget(self._get_key(name), key)
            if value is None:
                return default
            if deserialize:
                return _loads_cache_value(value)
            return value
        except Exception as exc:
            logger.error(f"Redis HGET 操作失败: name={name}, key={key}, error={exc}")
            return default

    async def hgetall(self, name: str, deserialize: bool = True) -> Dict[str, Any]:
        if self._redis is None:
            await self.connect()

        try:
            data = await self._redis.hgetall(self._get_key(name))
            if not deserialize:
                return data
            return {k: _loads_cache_value(v) for k, v in data.items()}
        except Exception as exc:
            logger.error(f"Redis HGETALL 操作失败: name={name}, error={exc}")
            return {}

    async def hdel(self, name: str, *keys: str) -> int:
        if self._redis is None:
            await self.connect()

        try:
            return await self._redis.hdel(self._get_key(name), *keys)
        except Exception as exc:
            logger.error(f"Redis HDEL 操作失败: name={name}, keys={keys}, error={exc}")
            return 0

    async def lpush(self, key: str, *values: Any, serialize: bool = True) -> int:
        if self._redis is None:
            await self.connect()

        try:
            prepared = (
                [_dumps_cache_value(v) if not isinstance(v, (str, bytes)) else v for v in values]
                if serialize
                else values
            )
            return await self._redis.lpush(self._get_key(key), *prepared)
        except Exception as exc:
            logger.error(f"Redis LPUSH 操作失败: key={key}, error={exc}")
            return 0

    async def rpush(self, key: str, *values: Any, serialize: bool = True) -> int:
        if self._redis is None:
            await self.connect()

        try:
            prepared = (
                [_dumps_cache_value(v) if not isinstance(v, (str, bytes)) else v for v in values]
                if serialize
                else values
            )
            return await self._redis.rpush(self._get_key(key), *prepared)
        except Exception as exc:
            logger.error(f"Redis RPUSH 操作失败: key={key}, error={exc}")
            return 0

    async def lpop(self, key: str, deserialize: bool = True) -> Any:
        if self._redis is None:
            await self.connect()

        try:
            value = await self._redis.lpop(self._get_key(key))
            if value is None:
                return None
            if deserialize:
                return _loads_cache_value(value)
            return value
        except Exception as exc:
            logger.error(f"Redis LPOP 操作失败: key={key}, error={exc}")
            return None

    async def rpop(self, key: str, deserialize: bool = True) -> Any:
        if self._redis is None:
            await self.connect()

        try:
            value = await self._redis.rpop(self._get_key(key))
            if value is None:
                return None
            if deserialize:
                return _loads_cache_value(value)
            return value
        except Exception as exc:
            logger.error(f"Redis RPOP 操作失败: key={key}, error={exc}")
            return None

    async def lrange(self, key: str, start: int = 0, end: int = -1, deserialize: bool = True) -> List[Any]:
        if self._redis is None:
            await self.connect()

        try:
            values = await self._redis.lrange(self._get_key(key), start, end)
            if not deserialize:
                return values
            return [_loads_cache_value(v) for v in values]
        except Exception as exc:
            logger.error(f"Redis LRANGE 操作失败: key={key}, error={exc}")
            return []

    async def llen(self, key: str) -> int:
        if self._redis is None:
            await self.connect()

        try:
            return await self._redis.llen(self._get_key(key))
        except Exception as exc:
            logger.error(f"Redis LLEN 操作失败: key={key}, error={exc}")
            return 0

    async def keys(self, pattern: str = "*") -> List[str]:
        if self._redis is None:
            await self.connect()

        try:
            full_pattern = self._get_key(pattern)
            matched: list[str] = []
            if hasattr(self._redis, "scan_iter"):
                async for key in self._redis.scan_iter(match=full_pattern, count=200):
                    matched.append(key)
            else:
                matched = list(await self._redis.keys(full_pattern))
            prefix = self._normalized_prefix()
            if prefix:
                prefix_with_sep = f"{prefix}:"
                return [k[len(prefix_with_sep) :] if k.startswith(prefix_with_sep) else k for k in matched]
            return matched
        except Exception as exc:
            logger.error(f"Redis SCAN/KEYS 操作失败: pattern={pattern}, error={exc}")
            return []

    async def flushdb(self) -> bool:
        if self._redis is None:
            await self.connect()

        try:
            await self._redis.flushdb()
            logger.warning(f"Redis 数据库 {self.db} 已清空")
            return True
        except Exception as exc:
            logger.error(f"Redis FLUSHDB 操作失败: error={exc}")
            return False


_common_redis_client: Optional[CustomRedisClient] = None


def get_common_redis_client(config: Optional[dict] = None) -> CustomRedisClient:
    """Return the process-wide Redis client singleton, reading settings lazily on first call."""
    global _common_redis_client
    if _common_redis_client is None:
        _common_redis_client = CustomRedisClient(config if config is not None else settings.common_redis_config)
    return _common_redis_client


async def close_common_redis_client() -> None:
    """Close and clear the global Redis client singleton."""
    global _common_redis_client
    if _common_redis_client is not None:
        client = _common_redis_client
        _common_redis_client = None
        await client.close()


@asynccontextmanager
async def redis_context(config: Optional[dict] = None):
    """Context manager for a short-lived Redis client connection."""
    client = CustomRedisClient(config if config is not None else settings.common_redis_config)
    try:
        await client.connect()
        yield client
    finally:
        await client.close()

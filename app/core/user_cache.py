"""Redis-backed cache for authenticated users with automatic fallback to the database."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import datetime
from typing import Optional

from tortoise.fields.relational import (
    BackwardFKRelation,
    ForeignKeyFieldInstance,
    ManyToManyFieldInstance,
)

from app.models.admin import User
from app.repositories import user_repository
from app.settings import settings
from app.utils.log_control import logger
from app.utils.redis_utils import get_common_redis_client

_CACHE_KEY_TEMPLATE = "auth:user:v1:{user_id}"
_REQUIRED_PAYLOAD_KEYS = ("id", "username", "is_active", "is_superuser", "session_version")

_field_names_cache: Optional[list[str]] = None


def _cache_key(user_id: int) -> str:
    return _CACHE_KEY_TEMPLATE.format(user_id=user_id)


def _cache_field_names() -> list[str]:
    """Resolve User scalar DB field names from fields_map (works before Tortoise.init)."""
    global _field_names_cache
    if _field_names_cache is None:
        relational = (ForeignKeyFieldInstance, ManyToManyFieldInstance, BackwardFKRelation)
        _field_names_cache = [
            name for name, field in User._meta.fields_map.items() if not isinstance(field, relational)
        ]
    return _field_names_cache


def _to_json_value(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


async def get_cached_user(user_id: int) -> Optional[User]:
    """Read a cached User (password is None); return None on miss, disabled Redis, or any error."""
    if not settings.REDIS_ENABLED:
        return None
    try:
        payload = await get_common_redis_client().get(_cache_key(user_id))
    except Exception as exc:
        logger.warning(f"认证用户缓存读取失败，回退数据库: {exc}")
        return None
    if not isinstance(payload, dict):
        return None
    if not all(key in payload for key in _REQUIRED_PAYLOAD_KEYS):
        logger.warning(f"认证用户缓存载荷残缺，按未命中处理: user_id={user_id}")
        return None
    try:
        return User._init_from_db(**payload)
    except Exception as exc:
        logger.warning(f"认证用户缓存反序列化失败，回退数据库: {exc}")
        return None


async def cache_user(user: User) -> None:
    """Write a User to Redis without password hash; swallow errors so auth never breaks."""
    if not settings.REDIS_ENABLED or user is None:
        return
    try:
        payload = {name: _to_json_value(getattr(user, name, None)) for name in _cache_field_names()}
        payload["password"] = None
        await get_common_redis_client().set(_cache_key(user.id), payload, expire=settings.AUTH_USER_CACHE_TTL)
    except Exception as exc:
        logger.warning(f"认证用户缓存写入失败（忽略）: {exc}")


async def invalidate_user_cache(user_id: int) -> None:
    """Invalidate a cached User immediately after session or profile mutations."""
    if not settings.REDIS_ENABLED:
        return
    key = _cache_key(user_id)
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            await asyncio.shield(get_common_redis_client().delete(key))
            return
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                await asyncio.sleep(0.02)
    logger.warning(f"认证用户缓存失效失败（已重试，忽略）: user_id={user_id}, err={last_exc}")


async def invalidate_users_cache(user_ids: Iterable[int]) -> None:
    """Batch-invalidate cached users with bounded concurrency after shared permission mutations."""
    if not settings.REDIS_ENABLED:
        return
    unique_ids = sorted({int(uid) for uid in user_ids if uid and int(uid) > 0})
    if not unique_ids:
        return
    semaphore = asyncio.Semaphore(20)

    async def _invalidate_one(uid: int) -> None:
        async with semaphore:
            await invalidate_user_cache(uid)

    await asyncio.gather(*(_invalidate_one(uid) for uid in unique_ids))


async def load_authed_user(user_id: int) -> Optional[User]:
    """Load an authenticated user from Redis cache when enabled, falling back to the database."""
    user = await get_cached_user(user_id)
    if user is not None:
        return user
    user = await user_repository.get(user_id)
    if user is not None:
        await cache_user(user)
    return user

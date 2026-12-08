"""Switch-aware dependency health checks for database, Redis, and MinIO."""

from __future__ import annotations

import asyncio

from tortoise import Tortoise

from app.settings import settings
from app.utils.log_control import logger
from app.utils.minio_utils import get_minio_client
from app.utils.redis_utils import get_common_redis_client

_DB_PROBE_TIMEOUT_SECONDS = 5.0
_MINIO_PROBE_TIMEOUT_SECONDS = 10.0


async def check_db() -> bool:
    """Probe the configured primary database connection via SELECT 1 with timeout."""
    try:
        conn = Tortoise.get_connection(settings.DB_CONNECTION)
        await asyncio.wait_for(conn.execute_query("SELECT 1"), timeout=_DB_PROBE_TIMEOUT_SECONDS)
        return True
    except Exception as exc:
        logger.warning(f"health/deps db 探测失败: {exc}")
        return False


async def check_redis() -> bool:
    """Probe Redis connectivity via PING."""
    try:
        client = get_common_redis_client()
        if client._redis is None:
            await client.connect()
        return bool(await client._redis.ping())
    except Exception as exc:
        logger.warning(f"health/deps redis 探测失败: {exc}")
        return False


async def check_minio() -> bool:
    """Probe MinIO reachability via list_buckets (0 buckets still counts as reachable)."""
    try:
        client = get_minio_client()
        await asyncio.wait_for(
            asyncio.to_thread(client._client.list_buckets),
            timeout=_MINIO_PROBE_TIMEOUT_SECONDS,
        )
        return True
    except Exception as exc:
        logger.warning(f"health/deps minio 探测失败: {exc}")
        return False


async def _probe_skipped() -> bool:
    return False


async def collect_deps_health() -> dict[str, str]:
    """Collect switch-aware dependency statuses: ok, err, or skip when disabled."""
    db_ok, redis_ok, minio_ok = await asyncio.gather(
        check_db(),
        check_redis() if settings.REDIS_ENABLED else _probe_skipped(),
        check_minio() if settings.MINIO_ENABLED else _probe_skipped(),
    )
    return {
        "db": "ok" if db_ok else "err",
        "redis": ("ok" if redis_ok else "err") if settings.REDIS_ENABLED else "skip",
        "minio": ("ok" if minio_ok else "err") if settings.MINIO_ENABLED else "skip",
    }

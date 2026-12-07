"""Helpers for running async coroutines cleanly inside Celery worker tasks."""

from __future__ import annotations

import asyncio
from typing import Any, Coroutine

from tortoise import Tortoise

from app.settings.config import settings
from app.utils import redis_utils
from app.utils.log_control import logger


async def _cleanup_redis_connections() -> None:
    """Close and reset the global Redis client singleton before the event loop closes."""
    try:
        if redis_utils._common_redis_client is not None:
            await redis_utils.close_common_redis_client()
            logger.debug("全局 Common Redis 客户端已关闭")
    except Exception as exc:
        logger.debug(f"清理全局 Common Redis 客户端失败: {exc}")


def run_async_task(coro: Coroutine) -> Any:
    """Execute an async task coroutine with isolated event loop, Tortoise, and Redis cleanup."""

    async def run_with_db():
        await Tortoise.init(config=settings.tortoise_orm, _create_db=False)
        try:
            return await coro
        finally:
            try:
                await Tortoise.close_connections()
            except Exception as exc:
                logger.debug(f"关闭数据库连接时异常（可忽略）: {exc}")

            try:
                await _cleanup_redis_connections()
            except Exception as exc:
                logger.debug(f"清理 Redis 连接时异常（可忽略）: {exc}")

    try:
        return asyncio.run(run_with_db())
    except Exception as exc:
        logger.error(f"任务执行异常: {exc}", exc_info=True)
        raise

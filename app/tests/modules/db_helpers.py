import asyncio
import sys

from tortoise import Tortoise
from tortoise.backends.base.executor import EXECUTOR_CACHE
from tortoise.context import _current_context, get_current_context

from app.settings import settings

MODEL_MODULES = ["app.models"]


async def reset_tortoise() -> None:
    """Reset Tortoise context state and executor SQL cache."""
    ctx = get_current_context()
    if ctx is not None:
        await ctx.close_connections()
        ctx._apps = None
        ctx._inited = False
        _current_context.set(None)
    EXECUTOR_CACHE.clear()


async def init_sqlite_memory() -> None:
    """Initialize an in-memory SQLite database with default connection alias."""
    await reset_tortoise()
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": MODEL_MODULES},
        use_tz=False,
        timezone="Asia/Shanghai",
    )
    await Tortoise.generate_schemas()


async def init_sqlite_memory_for_transactions() -> None:
    """Initialize an in-memory SQLite database bound to settings.DB_CONNECTION."""
    await reset_tortoise()
    await Tortoise.init(
        config={
            "connections": {settings.DB_CONNECTION: "sqlite://:memory:"},
            "apps": {"models": {"models": MODEL_MODULES, "default_connection": settings.DB_CONNECTION}},
        },
        use_tz=False,
        timezone="Asia/Shanghai",
    )
    await Tortoise.generate_schemas()


async def init_from_settings() -> None:
    """Initialize Tortoise using settings.tortoise_orm for integration tests."""
    await reset_tortoise()
    await Tortoise.init(config=settings.tortoise_orm)


def run_db_scenario(coro):
    """Run a DB test coroutine in an isolated event loop and clean up global state."""

    async def wrapper():
        try:
            redis_mod = sys.modules.get("app.utils.redis_utils")
            if redis_mod is not None:
                redis_mod._common_redis_client = None
            return await coro
        finally:
            await reset_tortoise()

    policy = asyncio.get_event_loop_policy()
    try:
        return asyncio.run(wrapper())
    finally:
        asyncio.set_event_loop_policy(policy)


def get_model(name: str):
    """Return a registered Tortoise model class by name."""
    return Tortoise.apps["models"][name]

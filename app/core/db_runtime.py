from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from tortoise.context import TortoiseContext, _current_context, get_current_context

from app.settings import settings


class DatabaseRuntime:
    """
    Manage the application-level TortoiseContext lifecycle and bind it at request/task boundaries.
    """

    def __init__(self) -> None:
        self._context: TortoiseContext | None = None

    @property
    def initialized(self) -> bool:
        return self._context is not None and self._context.inited

    @property
    def context(self) -> TortoiseContext:
        if not self.initialized or self._context is None:
            raise RuntimeError("数据库运行时尚未初始化")
        return self._context

    def ensure_initialized(self) -> None:
        if not self.initialized:
            raise RuntimeError("数据库运行时尚未初始化")

    async def initialize(self) -> TortoiseContext:
        if self.initialized and self._context is not None:
            return self._context

        existing = get_current_context()
        if existing is not None and existing.inited and existing._connections is not None:
            self._context = existing
            return existing

        context = TortoiseContext()
        token = _current_context.set(context)
        try:
            await context.init(config=settings.tortoise_orm)
        except Exception:
            await context.close_connections()
            context._apps = None
            context._inited = False
            raise
        finally:
            _current_context.reset(token)

        self._context = context
        return context

    @asynccontextmanager
    async def activate(self) -> AsyncIterator[TortoiseContext]:
        context = self.context
        token = _current_context.set(context)
        try:
            yield context
        finally:
            _current_context.reset(token)

    async def close(self) -> None:
        if self._context is None:
            return

        context = self._context
        self._context = None
        await context.close_connections()
        context._apps = None
        context._inited = False

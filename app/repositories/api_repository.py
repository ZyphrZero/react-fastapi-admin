from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from fastapi.routing import APIRoute, RouteContext, iter_route_contexts
from tortoise.expressions import Q

from app.models.admin import Api
from app.repositories.base import BaseRepository
from app.schemas.apis import ApiCreate, ApiUpdate


@dataclass(slots=True)
class ApiRouteDefinition:
    method: str
    path: str
    summary: str
    tags: str


class ApiRepository(BaseRepository[Api, ApiCreate, ApiUpdate]):
    def __init__(self) -> None:
        super().__init__(model=Api)

    async def exists_any(self) -> bool:
        return await self.model.exists()

    async def list_apis(self, *, page: int, page_size: int, search: Q) -> tuple[int, list[dict]]:
        total, api_objects = await self.list(page=page, page_size=page_size, search=search, order=["tags", "id"])
        data = await asyncio.gather(*(api.to_dict() for api in api_objects))
        return total, list(data)

    async def list_tags(self) -> list[dict]:
        api_objects = await self.model.all().only("tags")
        tag_counter = Counter(api.tags for api in api_objects if api.tags)
        return [
            {"label": tag, "value": tag, "count": count}
            for tag, count in sorted(tag_counter.items(), key=lambda item: item[0])
        ]

    async def list_all_for_permissions(self) -> list[dict]:
        api_objects = await self.model.all().order_by("tags", "path", "method")
        return list(await asyncio.gather(*(api.to_dict() for api in api_objects)))

    async def sync_routes(self, routes: Iterable[ApiRouteDefinition]) -> None:
        route_definitions = list(routes)
        existing_apis = await self.model.all()
        existing_map = {(api.method, api.path): api for api in existing_apis}
        current_keys = {(route.method, route.path) for route in route_definitions}

        stale_ids = [api.id for api in existing_apis if (api.method, api.path) not in current_keys]
        if stale_ids:
            await self.model.filter(id__in=stale_ids).delete()

        for route in route_definitions:
            existing = existing_map.get((route.method, route.path))
            if existing:
                existing.update_from_dict(
                    {
                        "method": route.method,
                        "path": route.path,
                        "summary": route.summary,
                        "tags": route.tags,
                    }
                )
                await existing.save()
                continue

            await self.model.create(
                method=route.method,
                path=route.path,
                summary=route.summary,
                tags=route.tags,
            )

    async def list_permission_keys(self) -> list[str]:
        api_objects = await self.model.all()
        return [f"{api.method.lower()}{api.path}" for api in api_objects]

    async def list_permission_keys_by_ids(self, api_ids: list[int]) -> list[str]:
        if not api_ids:
            return []

        api_objects = await self.model.filter(id__in=api_ids).all()
        return [f"{api.method.lower()}{api.path}" for api in api_objects]

    @staticmethod
    def iter_api_routes(routes: Iterable[object]) -> Iterator[RouteContext]:
        for route_context in iter_route_contexts(list(routes)):
            if isinstance(route_context.original_route, APIRoute):
                yield route_context

    @staticmethod
    def get_route_primary_method(route: APIRoute | RouteContext) -> str:
        methods = sorted(method for method in route.methods or [] if method not in {"HEAD", "OPTIONS"})
        return methods[0] if methods else "UNKNOWN"

    @staticmethod
    def require_route_summary(route: APIRoute | RouteContext) -> str:
        if not route.summary:
            raise ValueError(f"Route {ApiRepository.get_route_primary_method(route)} {route.path_format} must declare summary")
        return route.summary

    @staticmethod
    def validate_route_summaries(routes: Iterable[object]) -> None:
        for route in ApiRepository.iter_api_routes(routes):
            ApiRepository.require_route_summary(route)

    @staticmethod
    def join_route_path(path_prefix: str, path: str) -> str:
        if not path_prefix:
            return path

        normalized_prefix = f"/{path_prefix.strip('/')}"
        normalized_path = f"/{path.lstrip('/')}"
        return normalized_prefix if normalized_path == "/" else f"{normalized_prefix}{normalized_path}"

    @staticmethod
    def build_route_definitions(routes: Iterable[object], *, path_prefix: str = "") -> list[ApiRouteDefinition]:
        definitions: list[ApiRouteDefinition] = []
        for route in ApiRepository.iter_api_routes(routes):
            if not route.dependencies:
                continue
            if (route.openapi_extra or {}).get("skip_api_catalog"):
                continue

            methods = [method for method in (route.methods or ()) if method not in {"HEAD", "OPTIONS"}]
            if not methods:
                continue

            definitions.append(
                ApiRouteDefinition(
                    method=ApiRepository.get_route_primary_method(route),
                    path=ApiRepository.join_route_path(path_prefix, route.path_format or ""),
                    summary=ApiRepository.require_route_summary(route),
                    tags=str(route.tags[0]) if route.tags else "未分类",
                )
            )

        return definitions


api_repository = ApiRepository()

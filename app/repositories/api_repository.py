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
    _route_context_cache: dict[int, tuple[int, tuple[RouteContext, ...]]] = {}

    def __init__(self) -> None:
        super().__init__(model=Api)

    async def exists_any(self) -> bool:
        return await self.model.exists()

    async def list_apis(self, *, page: int, page_size: int, search: Q) -> tuple[int, list[dict]]:
        total, api_objects = await self.list(
            page=page,
            page_size=page_size,
            search=search,
            order=["tags", "path", "method"],
        )
        data = await asyncio.gather(*(api.to_dict() for api in api_objects))
        return total, list(data)

    async def list_all(self) -> list[Api]:
        return await self.model.all().order_by("tags", "path", "method")

    async def list_tags(self) -> list[dict]:
        api_objects = await self.model.all().only("tags")
        tag_counter = Counter(api.tags for api in api_objects if api.tags)
        return [
            {"label": tag, "value": tag, "count": count}
            for tag, count in sorted(tag_counter.items(), key=lambda item: item[0])
        ]

    async def list_method_counts(self, search: Q | None = None) -> dict[str, int]:
        query = self.model.filter(search) if search is not None else self.model.all()
        methods = await query.values_list("method", flat=True)
        counter = Counter(str(getattr(method, "value", method)) for method in methods if method)
        return dict(sorted(counter.items(), key=lambda item: item[0]))

    async def list_all_for_permissions(self) -> list[dict]:
        api_objects = await self.model.all().order_by("tags", "path", "method")
        return list(await asyncio.gather(*(api.to_dict() for api in api_objects)))

    async def sync_routes(
        self,
        routes: Iterable[ApiRouteDefinition],
        *,
        overwrite_custom: bool = False,
    ) -> dict[str, object]:
        deduped_routes: dict[tuple[str, str], ApiRouteDefinition] = {}
        for route in routes:
            raw_method = getattr(route.method, "value", route.method)
            key = (str(raw_method).upper(), route.path)
            deduped_routes[key] = ApiRouteDefinition(
                method=key[0],
                path=route.path,
                summary=route.summary,
                tags=route.tags,
            )

        route_definitions = list(deduped_routes.values())
        existing_apis = await self.model.all()
        existing_map = {(str(getattr(api.method, "value", api.method)).upper(), api.path): api for api in existing_apis}
        current_keys = set(deduped_routes.keys())

        stale_ids = [
            api.id
            for api in existing_apis
            if (str(getattr(api.method, "value", api.method)).upper(), api.path) not in current_keys
        ]
        if stale_ids:
            await self.model.filter(id__in=stale_ids).delete()

        created_count = 0
        updated_count = 0
        preserved_custom_count = 0
        unchanged_count = 0

        for key, route in deduped_routes.items():
            existing = existing_map.get(key)
            if existing:
                if existing.is_customized and not overwrite_custom:
                    if existing.summary == route.summary and existing.tags == route.tags:
                        existing.is_customized = False
                        await existing.save(update_fields=["is_customized", "updated_at"])
                        unchanged_count += 1
                    else:
                        preserved_custom_count += 1
                    continue

                if existing.summary != route.summary or existing.tags != route.tags or existing.is_customized:
                    existing.summary = route.summary
                    existing.tags = route.tags
                    existing.is_customized = False
                    await existing.save(update_fields=["summary", "tags", "is_customized", "updated_at"])
                    updated_count += 1
                else:
                    unchanged_count += 1
                continue

            await self.model.create(
                method=route.method,
                path=route.path,
                summary=route.summary,
                tags=route.tags,
                is_customized=False,
            )
            created_count += 1

        return {
            "created": created_count,
            "updated": updated_count,
            "removed": len(stale_ids),
            "preserved_custom": preserved_custom_count,
            "unchanged": unchanged_count,
            "total": len(route_definitions),
            "removed_ids": stale_ids,
        }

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

    @classmethod
    def get_cached_app_routes(cls, app: object) -> tuple[RouteContext, ...]:
        routes = getattr(app, "routes", None)
        if routes is None:
            return ()
        route_list = list(routes)
        app_id = id(app)
        cached = cls._route_context_cache.get(app_id)
        if cached is not None and cached[0] == len(route_list):
            return cached[1]
        flattened = tuple(cls.iter_api_routes(route_list))
        if len(cls._route_context_cache) > 16:
            cls._route_context_cache.clear()
        cls._route_context_cache[app_id] = (len(route_list), flattened)
        return flattened

    @staticmethod
    def get_route_primary_method(route: APIRoute | RouteContext) -> str:
        methods = sorted(method for method in route.methods or [] if method not in {"HEAD", "OPTIONS"})
        return methods[0] if methods else "UNKNOWN"

    @staticmethod
    def require_route_summary(route: APIRoute | RouteContext) -> str:
        if not route.summary:
            raise ValueError(
                f"Route {ApiRepository.get_route_primary_method(route)} {route.path_format} must declare summary"
            )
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

            methods = sorted(method for method in (route.methods or ()) if method not in {"HEAD", "OPTIONS"})
            if not methods:
                continue

            full_path = ApiRepository.join_route_path(path_prefix, route.path_format or "")
            summary = ApiRepository.require_route_summary(route)
            primary_tag = str(route.tags[0]) if route.tags else "未分类"

            for method in methods:
                definitions.append(
                    ApiRouteDefinition(
                        method=method,
                        path=full_path,
                        summary=summary,
                        tags=primary_tag,
                    )
                )

        return definitions


api_repository = ApiRepository()

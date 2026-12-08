from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from tortoise.expressions import Q

from app.api.catalog import build_api_catalog_route_definitions
from app.core.exceptions import InvalidParameterError, RecordNotFoundError, ValidationError
from app.core.transactions import managed_transaction
from app.repositories import api_repository, role_repository
from app.repositories.api_repository import ApiRouteDefinition
from app.schemas.apis import ApiBatchTagsUpdate, ApiTagRename, ApiUpdate


class ApiAdminService:
    @staticmethod
    def _build_catalog_map(
        route_definitions: Iterable[ApiRouteDefinition] | None = None,
    ) -> dict[tuple[str, str], ApiRouteDefinition]:
        definitions = (
            list(route_definitions) if route_definitions is not None else build_api_catalog_route_definitions()
        )
        return {(str(route.method).upper(), route.path): route for route in definitions}

    def _enrich_api_item(
        self,
        item: dict,
        *,
        catalog_map: dict[tuple[str, str], ApiRouteDefinition],
        role_counts: dict[int, int],
    ) -> dict:
        raw_method = item.get("method")
        method = str(getattr(raw_method, "value", raw_method) or "").upper()
        path = str(item.get("path") or "")
        catalog_route = catalog_map.get((method, path))
        in_catalog = catalog_route is not None
        differs_from_code = bool(
            catalog_route
            and ((item.get("summary") or "") != catalog_route.summary or (item.get("tags") or "") != catalog_route.tags)
        )
        is_customized = bool(item.get("is_customized")) or differs_from_code
        return {
            **item,
            "method": method,
            "permission_code": f"{method.lower()}{path}" if method and path else "",
            "in_catalog": in_catalog,
            "status": "customized" if is_customized else ("synced" if in_catalog else "stale"),
            "is_customized": is_customized,
            "code_summary": catalog_route.summary if catalog_route else None,
            "code_tags": catalog_route.tags if catalog_route else None,
            "role_count": role_counts.get(int(item["id"]), 0) if item.get("id") is not None else 0,
        }

    def build_search_query(
        self,
        *,
        path: str | None = None,
        summary: str | None = None,
        method: str | None = None,
        tags: str | None = None,
        keyword: str | None = None,
    ) -> Q:
        query = Q()
        if keyword and keyword.strip():
            kw = keyword.strip()
            query &= Q(path__icontains=kw) | Q(summary__icontains=kw) | Q(tags__icontains=kw)
        if path and path.strip():
            query &= Q(path__icontains=path.strip())
        if summary and summary.strip():
            query &= Q(summary__icontains=summary.strip())
        if method and method.strip() and method.strip().lower() != "all":
            query &= Q(method=method.strip().upper())
        if tags and tags.strip():
            tag_values = [item.strip() for item in tags.split(",") if item.strip()]
            if tag_values:
                query &= Q(tags__in=tag_values)
        return query

    async def list_apis(
        self,
        *,
        page: int,
        page_size: int,
        path: str | None = None,
        summary: str | None = None,
        method: str | None = None,
        tags: str | None = None,
        keyword: str | None = None,
        status: str | None = None,
    ) -> dict:
        catalog_map = self._build_catalog_map()
        role_counts = await role_repository.count_roles_by_api_id()
        all_apis = await api_repository.list_all()

        method_counter: Counter[str] = Counter()
        tag_set: set[str] = set()
        db_keys: set[tuple[str, str]] = set()
        synced_ids: list[int] = []
        customized_ids: list[int] = []
        stale_ids: list[int] = []

        for api_obj in all_apis:
            api_method = str(getattr(api_obj.method, "value", api_obj.method)).upper()
            key = (api_method, api_obj.path)
            db_keys.add(key)
            method_counter[api_method] += 1
            if api_obj.tags:
                tag_set.add(api_obj.tags)

            catalog_route = catalog_map.get(key)
            if catalog_route is None:
                stale_ids.append(api_obj.id)
            else:
                synced_ids.append(api_obj.id)
                if (
                    api_obj.is_customized
                    or api_obj.summary != catalog_route.summary
                    or api_obj.tags != catalog_route.tags
                ):
                    customized_ids.append(api_obj.id)

        untracked_count = sum(1 for key in catalog_map if key not in db_keys)

        search_query = self.build_search_query(
            path=path,
            summary=summary,
            method=method,
            tags=tags,
            keyword=keyword,
        )
        normalized_status = (status or "").strip().lower()
        if normalized_status and normalized_status != "all":
            if normalized_status == "stale":
                target_ids = stale_ids
            elif normalized_status == "customized":
                target_ids = customized_ids
            elif normalized_status == "synced":
                target_ids = synced_ids
            else:
                target_ids = [api_obj.id for api_obj in all_apis]
            search_query &= Q(id__in=target_ids) if target_ids else Q(id=-1)

        total, raw_items = await api_repository.list_apis(
            page=page,
            page_size=page_size,
            search=search_query,
        )
        data = [self._enrich_api_item(item, catalog_map=catalog_map, role_counts=role_counts) for item in raw_items]

        return {
            "data": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": {
                "total_apis": len(all_apis),
                "catalog_total": len(catalog_map),
                "synced_count": len(synced_ids),
                "stale_count": len(stale_ids),
                "customized_count": len(customized_ids),
                "untracked_count": untracked_count,
                "tag_count": len(tag_set),
                "method_counts": dict(sorted(method_counter.items(), key=lambda item: item[0])),
            },
        }

    async def get_api_detail(self, api_id: int) -> dict:
        api = await api_repository.get_or_raise(api_id, "API不存在")
        raw_item = await api.to_dict()
        catalog_map = self._build_catalog_map()
        role_counts = await role_repository.count_roles_by_api_id()
        return self._enrich_api_item(raw_item, catalog_map=catalog_map, role_counts=role_counts)

    async def update_api(self, api_in: ApiUpdate) -> dict:
        summary = api_in.summary.strip()
        tags = api_in.tags.strip()
        if not summary:
            raise ValidationError("API 描述不能为空")
        if not tags:
            raise ValidationError("API 标签不能为空")

        existing = await api_repository.get_or_raise(api_in.id, "API不存在")
        catalog_map = self._build_catalog_map()
        method = str(getattr(existing.method, "value", existing.method)).upper()
        catalog_route = catalog_map.get((method, existing.path))
        is_customized = bool(catalog_route is None or summary != catalog_route.summary or tags != catalog_route.tags)

        updated = await api_repository.update(
            api_in.id,
            {"summary": summary, "tags": tags, "is_customized": is_customized},
        )
        raw_item = await updated.to_dict()
        role_counts = await role_repository.count_roles_by_api_id()
        return self._enrich_api_item(raw_item, catalog_map=catalog_map, role_counts=role_counts)

    async def batch_update_tags(self, payload: ApiBatchTagsUpdate) -> dict[str, int]:
        target_tag = payload.tags.strip()
        if not target_tag:
            raise ValidationError("目标模块标签不能为空")
        unique_ids = sorted({int(api_id) for api_id in payload.api_ids if api_id is not None})
        if not unique_ids:
            raise InvalidParameterError("请选择要调整模块的 API")

        apis = await api_repository.model.filter(id__in=unique_ids).all()
        if not apis:
            raise RecordNotFoundError("未找到匹配的 API 接口")

        catalog_map = self._build_catalog_map()
        updated_count = 0
        async with managed_transaction():
            for api_obj in apis:
                method = str(getattr(api_obj.method, "value", api_obj.method)).upper()
                catalog_route = catalog_map.get((method, api_obj.path))
                is_customized = bool(
                    catalog_route is None
                    or api_obj.summary != catalog_route.summary
                    or target_tag != catalog_route.tags
                )
                if api_obj.tags != target_tag or api_obj.is_customized != is_customized:
                    api_obj.tags = target_tag
                    api_obj.is_customized = is_customized
                    await api_obj.save(update_fields=["tags", "is_customized", "updated_at"])
                    updated_count += 1

        return {"updated": updated_count, "total": len(apis)}

    async def rename_tag(self, payload: ApiTagRename) -> dict[str, int]:
        old_tag = payload.old_tag.strip()
        new_tag = payload.new_tag.strip()
        if not old_tag or not new_tag:
            raise ValidationError("模块名称不能为空")
        if old_tag == new_tag:
            return {"updated": 0}

        apis = await api_repository.model.filter(tags=old_tag).all()
        if not apis:
            raise RecordNotFoundError(f"模块「{old_tag}」不存在或无关联接口")

        catalog_map = self._build_catalog_map()
        async with managed_transaction():
            for api_obj in apis:
                method = str(getattr(api_obj.method, "value", api_obj.method)).upper()
                catalog_route = catalog_map.get((method, api_obj.path))
                is_customized = bool(
                    catalog_route is None or api_obj.summary != catalog_route.summary or new_tag != catalog_route.tags
                )
                api_obj.tags = new_tag
                api_obj.is_customized = is_customized
                await api_obj.save(update_fields=["tags", "is_customized", "updated_at"])

        return {"updated": len(apis)}

    async def delete_api(self, api_id: int) -> None:
        await api_repository.get_or_raise(api_id, "API不存在")
        async with managed_transaction():
            await api_repository.remove(api_id)
            await role_repository.remove_api_ids([api_id])

    async def refresh_api_catalog(
        self,
        route_definitions: Iterable[ApiRouteDefinition],
        *,
        overwrite_custom: bool = False,
    ) -> dict[str, int]:
        async with managed_transaction():
            sync_result = await api_repository.sync_routes(
                route_definitions,
                overwrite_custom=overwrite_custom,
            )
            removed_ids = list(sync_result.get("removed_ids") or [])
            cleaned_roles = await role_repository.remove_api_ids(removed_ids) if removed_ids else 0

        return {
            "created": int(sync_result["created"]),
            "updated": int(sync_result["updated"]),
            "removed": int(sync_result["removed"]),
            "preserved_custom": int(sync_result["preserved_custom"]),
            "unchanged": int(sync_result["unchanged"]),
            "total": int(sync_result["total"]),
            "cleaned_roles": cleaned_roles,
        }

    async def get_api_tags(self) -> list[dict]:
        return await api_repository.list_tags()


api_admin_service = ApiAdminService()

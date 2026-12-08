from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Iterable
from typing import TypedDict

from tortoise.expressions import Q
from tortoise.functions import Count

from app.models.admin import Role, User
from app.repositories.base import BaseRepository
from app.schemas.roles import RoleCreate, RoleUpdate


class PermissionBundle(TypedDict):
    menu_paths: list[str]
    api_ids: list[int]


class RoleRepository(BaseRepository[Role, RoleCreate, RoleUpdate]):
    def __init__(self) -> None:
        super().__init__(model=Role)

    async def exists_any(self) -> bool:
        return await self.model.exists()

    async def get_by_name(self, name: str) -> Role | None:
        return await self.model.filter(name=name).first()

    async def exists_by_name(self, name: str, *, exclude_id: int | None = None) -> bool:
        query = self.model.filter(name=name)
        if exclude_id is not None:
            query = query.exclude(id=exclude_id)
        return await query.exists()

    async def list_roles(self, *, page: int, page_size: int, search: Q) -> tuple[int, list[dict]]:
        total, role_objects = await self.list(page=page, page_size=page_size, search=search, order=["id"])
        role_data = await asyncio.gather(*(role.to_dict() for role in role_objects))
        role_ids = [role.id for role in role_objects]

        count_map: dict[int, int] = {}
        if role_ids:
            count_rows = (
                await self.model.filter(id__in=role_ids)
                .annotate(user_count=Count("user_roles__id"))
                .group_by("id")
                .values("id", "user_count")
            )
            count_map = {int(row["id"]): int(row["user_count"] or 0) for row in count_rows}

        for item in role_data:
            item["user_count"] = count_map.get(int(item["id"]), 0)
            item["menu_count"] = len(item.get("menu_paths") or [])
            item["api_count"] = len(item.get("api_ids") or [])

        return total, role_data

    async def count_users_for_role(self, role_id: int) -> int:
        return await User.filter(roles__id=role_id).distinct().count()

    async def list_permissions_for_user(self, user_id: int) -> PermissionBundle:
        permission_rows = await self.model.filter(user_roles__id=user_id).all().values("menu_paths", "api_ids")
        menu_paths: set[str] = set()
        api_ids: set[int] = set()

        for row in permission_rows:
            menu_paths.update(row.get("menu_paths") or [])
            api_ids.update(int(api_id) for api_id in (row.get("api_ids") or []))

        return {
            "menu_paths": sorted(menu_paths),
            "api_ids": sorted(api_ids),
        }

    async def list_permissions_for_role_ids(self, role_ids: list[int]) -> PermissionBundle:
        if not role_ids:
            return {"menu_paths": [], "api_ids": []}

        permission_rows = await self.model.filter(id__in=role_ids).all().values("menu_paths", "api_ids")
        menu_paths: set[str] = set()
        api_ids: set[int] = set()

        for row in permission_rows:
            menu_paths.update(row.get("menu_paths") or [])
            api_ids.update(int(api_id) for api_id in (row.get("api_ids") or []))

        return {
            "menu_paths": sorted(menu_paths),
            "api_ids": sorted(api_ids),
        }

    async def count_roles_by_api_id(self) -> dict[int, int]:
        rows = await self.model.all().values_list("api_ids", flat=True)
        counter: Counter[int] = Counter()
        for api_ids in rows:
            if not api_ids:
                continue
            for raw_id in set(api_ids):
                try:
                    counter[int(raw_id)] += 1
                except (TypeError, ValueError):
                    continue
        return dict(counter)

    async def remove_api_ids(self, api_ids: Iterable[int]) -> int:
        target_ids = {int(api_id) for api_id in api_ids}
        if not target_ids:
            return 0

        roles = await self.model.all()
        updated_roles = 0
        for role in roles:
            current_ids = [int(item) for item in (role.api_ids or [])]
            next_ids = [item for item in current_ids if item not in target_ids]
            if len(next_ids) != len(current_ids):
                role.api_ids = next_ids
                await role.save(update_fields=["api_ids", "updated_at"])
                updated_roles += 1
        return updated_roles


role_repository = RoleRepository()

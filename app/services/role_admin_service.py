from __future__ import annotations

import asyncio
from weakref import WeakKeyDictionary

from tortoise import Tortoise
from tortoise.exceptions import IntegrityError
from tortoise.expressions import Q

from app.core.exceptions import AuthorizationError, ValidationError
from app.core.navigation import (
    find_unknown_menu_paths,
    get_assignable_menu_tree,
    normalize_menu_paths,
)
from app.core.transactions import managed_transaction
from app.core.user_cache import invalidate_users_cache
from app.models import User
from app.repositories import api_repository, role_repository
from app.schemas.roles import RoleCreate, RoleUpdate
from app.services.admin_permission_service import admin_permission_service


BUILTIN_ROLE_NAMES = {"管理员", "普通用户"}

_role_mutation_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def _get_role_mutation_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _role_mutation_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _role_mutation_locks[loop] = lock
    return lock


class RoleAdminService:
    def build_search_query(self, role_name: str = "") -> Q:
        if not role_name or not role_name.strip():
            return Q()
        kw = role_name.strip()
        id_candidate = kw.removeprefix("#").strip()
        q = Q(name__icontains=kw) | Q(desc__icontains=kw)
        if id_candidate.isdigit():
            q |= Q(id=int(id_candidate))
        return q

    async def list_roles(self, *, page: int, page_size: int, role_name: str = "") -> dict:
        total, data = await role_repository.list_roles(
            page=page,
            page_size=page_size,
            search=self.build_search_query(role_name),
        )
        for item in data:
            item["is_builtin"] = item.get("name") in BUILTIN_ROLE_NAMES

        all_roles = await role_repository.model.all().only("id", "name")
        total_roles = len(all_roles)
        builtin_count = sum(1 for r in all_roles if r.name in BUILTIN_ROLE_NAMES)
        assigned_users_total = await User.filter(roles__id__not_isnull=True).distinct().count() if total_roles else 0

        return {
            "data": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": {
                "total_roles": total_roles,
                "builtin_count": builtin_count,
                "custom_count": max(0, total_roles - builtin_count),
                "assigned_users_total": assigned_users_total,
            },
        }

    async def get_role_detail(self, role_id: int) -> dict:
        role = await role_repository.get_or_raise(role_id, "角色不存在")
        data = await role.to_dict()
        data["menu_paths"] = sorted(data.get("menu_paths") or [])
        data["api_ids"] = sorted(int(api_id) for api_id in (data.get("api_ids") or []))
        data["menu_count"] = len(data["menu_paths"])
        data["api_count"] = len(data["api_ids"])
        return data

    async def get_permission_options(self) -> dict:
        api_items = await api_repository.list_all_for_permissions()
        api_groups: dict[str, list[dict]] = {}

        for api_item in api_items:
            tag_name = api_item.get("tags") or "未分类"
            api_groups.setdefault(tag_name, []).append(api_item)

        grouped_options = [
            {"tag": tag, "items": items} for tag, items in sorted(api_groups.items(), key=lambda item: item[0])
        ]

        return {
            "menu_tree": get_assignable_menu_tree(),
            "api_groups": grouped_options,
        }

    async def _normalize_role_permissions(
        self,
        *,
        menu_paths: list[str] | None,
        api_ids: list[int] | None,
    ) -> tuple[list[str], list[int]]:
        next_menu_paths = list(menu_paths or [])
        unknown_menu_paths = find_unknown_menu_paths(next_menu_paths)
        if unknown_menu_paths:
            raise ValidationError(f"菜单权限不存在: {', '.join(unknown_menu_paths)}")

        normalized_menu_paths = normalize_menu_paths(next_menu_paths)
        normalized_api_ids = sorted({int(api_id) for api_id in (api_ids or [])})

        if normalized_api_ids:
            existing_api_ids = set(
                await api_repository.model.filter(id__in=normalized_api_ids).values_list("id", flat=True)
            )
            missing_api_ids = [str(api_id) for api_id in normalized_api_ids if api_id not in existing_api_ids]
            if missing_api_ids:
                raise ValidationError(f"API权限不存在: {', '.join(missing_api_ids)}")

        return normalized_menu_paths, normalized_api_ids

    async def create_role(self, role_in: RoleCreate, *, actor: User) -> None:
        if await role_repository.exists_by_name(role_in.name):
            raise ValidationError("该角色名称已存在")
        menu_paths, api_ids = await self._normalize_role_permissions(
            menu_paths=role_in.menu_paths,
            api_ids=role_in.api_ids,
        )
        await admin_permission_service.ensure_can_create_role(
            actor=actor,
            menu_paths=menu_paths,
            api_ids=api_ids,
        )
        try:
            async with managed_transaction():
                await role_repository.create(
                    {
                        "name": role_in.name,
                        "desc": role_in.desc,
                        "menu_paths": menu_paths,
                        "api_ids": api_ids,
                    }
                )
        except IntegrityError as exc:
            raise ValidationError("该角色名称已存在") from exc

    async def update_role(self, role_in: RoleUpdate, *, actor: User) -> None:
        permissions_changed = False
        async with _get_role_mutation_lock():
            current_role = await role_repository.get_or_raise(role_in.id, "角色不存在")
            current_name = getattr(current_role, "name", "")
            is_builtin = current_name in BUILTIN_ROLE_NAMES
            if is_builtin:
                if not actor.is_superuser:
                    raise AuthorizationError("只有超级管理员可以修改内置系统角色")
                if role_in.name is not None and role_in.name != current_name:
                    raise ValidationError("内置系统角色禁止重命名")

            if role_in.name and await role_repository.exists_by_name(role_in.name, exclude_id=role_in.id):
                raise ValidationError("该角色名称已存在")

            update_data = role_in.model_dump(exclude_unset=True, exclude={"id"})
            if "menu_paths" in update_data or "api_ids" in update_data:
                permissions_changed = True
                menu_paths, api_ids = await self._normalize_role_permissions(
                    menu_paths=update_data.get("menu_paths", current_role.menu_paths),
                    api_ids=update_data.get("api_ids", current_role.api_ids),
                )
                await admin_permission_service.ensure_can_update_role(
                    actor=actor,
                    current_role=current_role,
                    next_menu_paths=menu_paths,
                    next_api_ids=api_ids,
                )
                update_data["menu_paths"] = menu_paths
                update_data["api_ids"] = api_ids
            else:
                await admin_permission_service.ensure_can_manage_role(actor=actor, role=current_role, action="修改")

            try:
                async with managed_transaction():
                    await role_repository.update(role_in.id, update_data)
            except IntegrityError as exc:
                raise ValidationError("该角色名称已存在") from exc

        if permissions_changed and getattr(Tortoise, "_inited", False):
            affected_user_ids = list(
                await User.filter(roles__id=role_in.id).distinct().values_list("id", flat=True)
            )
            if affected_user_ids:
                await invalidate_users_cache(affected_user_ids)

    async def delete_role(self, role_id: int, *, actor: User) -> None:
        role = await role_repository.get_or_raise(role_id, "角色不存在")
        if getattr(role, "name", "") in BUILTIN_ROLE_NAMES:
            raise ValidationError("内置系统角色禁止删除")
        await admin_permission_service.ensure_can_manage_role(actor=actor, role=role, action="删除")
        if getattr(Tortoise, "_inited", False):
            assigned_count = await role_repository.count_users_for_role(role_id)
            if assigned_count > 0:
                raise ValidationError(f"该角色已分配给 {assigned_count} 名用户，请先解除绑定后再删除")
        async with managed_transaction():
            await role_repository.remove(role_id)


role_admin_service = RoleAdminService()

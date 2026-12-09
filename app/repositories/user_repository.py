from __future__ import annotations

from collections.abc import Iterable

from tortoise import Tortoise
from tortoise.expressions import F, Q

from app.core.exceptions import InvalidParameterError, ValidationError
from app.models.admin import Role, User, generate_user_uuid
from app.repositories.base import BaseRepository
from app.schemas.users import UserCreate, UserUpdate
from app.utils.datetime_utils import app_now


class UserRepository(BaseRepository[User, UserCreate, UserUpdate]):
    def __init__(self) -> None:
        super().__init__(model=User)

    async def allocate_unique_uuid(self) -> str:
        for _ in range(8):
            candidate = generate_user_uuid()
            if not await self.model.filter(uuid=candidate).exists():
                return candidate
        raise RuntimeError("无法分配唯一用户标识，请重试")

    async def create(self, obj_in):
        if isinstance(obj_in, dict) and not obj_in.get("uuid"):
            obj_in = {**obj_in, "uuid": await self.allocate_unique_uuid()}
        return await super().create(obj_in)

    async def exists_any(self) -> bool:
        return await self.model.exists()

    async def get_first(self) -> User | None:
        return await self.model.all().first()

    async def get_by_email(self, email: str) -> User | None:
        return await self.model.filter(email=email).first()

    async def get_by_username(self, username: str) -> User | None:
        return await self.model.filter(username=username).first()

    async def list_uuid_map_by_ids(self, user_ids: Iterable[int]) -> dict[int, str]:
        unique_ids = sorted({int(uid) for uid in user_ids if uid and int(uid) > 0})
        if not unique_ids:
            return {}
        rows = await self.model.filter(id__in=unique_ids).values("id", "uuid")
        return {int(row["id"]): str(row["uuid"] or "") for row in rows if row.get("uuid")}

    async def list_ids_by_uuid(self, user_uuid: str) -> list[int]:
        cleaned = (user_uuid or "").strip()
        if not cleaned:
            return []
        ids = await self.model.filter(uuid__icontains=cleaned).values_list("id", flat=True)
        return [int(uid) for uid in ids]

    async def list_users(
        self,
        *,
        page: int,
        page_size: int,
        search: Q,
        distinct: bool = False,
    ) -> tuple[int, list[User]]:
        if not distinct:
            return await self.list(
                page=page,
                page_size=page_size,
                search=search,
                order=["id"],
                prefetch_related=["roles"],
            )

        if page < 1:
            raise InvalidParameterError("页码必须大于0")
        if page_size < 1:
            raise InvalidParameterError("页面大小必须大于0")
        if page_size > 1000:
            raise InvalidParameterError("页面大小不能超过1000")

        query = self.model.filter(search).distinct()
        total = await query.count()
        if total == 0:
            return 0, []
        page_ids = list(
            await query.order_by("id")
            .offset((page - 1) * page_size)
            .limit(page_size)
            .values_list("id", flat=True)
        )
        if not page_ids:
            return total, []
        items = await self.model.filter(id__in=page_ids).order_by("id").prefetch_related("roles")
        return total, list(items)

    async def get_user_summary(self) -> dict[str, int]:
        total_users = await self.model.all().count()
        active_count = await self.model.filter(is_active=True).count()
        superuser_count = await self.model.filter(is_superuser=True).count()
        return {
            "total_users": total_users,
            "active_count": active_count,
            "inactive_count": max(0, total_users - active_count),
            "superuser_count": superuser_count,
        }

    async def update_last_login(self, user_id: int) -> None:
        now = app_now()
        updated = await self.model.filter(id=user_id).update(last_login=now, updated_at=now)
        if not updated:
            await self.get_or_raise(user_id, "用户不存在")

    async def bump_session_version(self, user: User) -> int:
        user.session_version += 1
        await user.save(update_fields=["session_version", "updated_at"])
        return user.session_version

    async def invalidate_sessions(self, user_id: int) -> None:
        if not getattr(Tortoise, "_inited", False):
            return
        await self.model.filter(id=user_id).update(
            session_version=F("session_version") + 1,
            refresh_token_jti=None,
            updated_at=app_now(),
        )

    async def count_superusers(self) -> int:
        return await self.model.filter(is_superuser=True).count()

    async def count_active_superusers(self) -> int:
        return await self.model.filter(is_superuser=True, is_active=True).count()

    async def assign_roles(self, user: User, role_ids: list[int]) -> None:
        role_objects = await Role.filter(id__in=role_ids).all()
        role_map = {role.id: role for role in role_objects}
        missing_role_ids = [role_id for role_id in role_ids if role_id not in role_map]
        if missing_role_ids:
            raise ValidationError(f"角色不存在: {', '.join(str(role_id) for role_id in missing_role_ids)}")

        await user.roles.clear()
        if not role_ids:
            return

        for role_id in role_ids:
            await user.roles.add(role_map[role_id])


user_repository = UserRepository()

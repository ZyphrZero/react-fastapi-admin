from __future__ import annotations

import asyncio
from contextlib import nullcontext
from weakref import WeakKeyDictionary

from tortoise import Tortoise
from tortoise.exceptions import IntegrityError
from tortoise.expressions import Q

from app.core.exceptions import RecordNotFoundError, ValidationError
from app.core.transactions import managed_transaction
from app.core.user_cache import invalidate_user_cache
from app.models import Role, User
from app.repositories import role_repository, user_repository
from app.schemas.users import ResetPasswordRequest, UserCreate, UserUpdate
from app.services.admin_permission_service import admin_permission_service
from app.services.auth_service import USER_RESPONSE_EXCLUDED_FIELDS
from app.settings.config import settings
from app.utils.password import get_password_hash, validate_password_strength, verify_password

_superuser_mutation_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def _get_superuser_mutation_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _superuser_mutation_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _superuser_mutation_locks[loop] = lock
    return lock


def _supports_row_for_update() -> bool:
    if not getattr(Tortoise, "_inited", False):
        return False
    try:
        conn = Tortoise.get_connection(settings.DB_CONNECTION)
    except Exception:
        return False
    dialect = str(getattr(getattr(conn, "capabilities", None), "dialect", "") or "").lower()
    return dialect in {"mysql", "postgres"}


class UserAdminService:
    def build_search_query(
        self,
        *,
        username: str = "",
        nickname: str = "",
        email: str = "",
        keyword: str = "",
        is_active: bool | None = None,
        is_superuser: bool | None = None,
        role_id: int | None = None,
    ) -> Q:
        query = Q()
        if keyword and keyword.strip():
            kw = keyword.strip()
            id_text = kw.removeprefix("#").strip()
            kw_q = (
                Q(uuid__icontains=kw)
                | Q(username__icontains=kw)
                | Q(nickname__icontains=kw)
                | Q(email__icontains=kw)
                | Q(phone__icontains=kw)
            )
            if id_text.isdigit():
                kw_q |= Q(id=int(id_text))
            query &= kw_q
        if username and username.strip():
            u_kw = username.strip()
            id_candidate = u_kw.removeprefix("#").strip()
            if u_kw.startswith("#") and id_candidate.isdigit():
                query &= Q(id=int(id_candidate))
            else:
                query &= Q(username__icontains=u_kw)
        if nickname and nickname.strip():
            query &= Q(nickname__icontains=nickname.strip())
        if email and email.strip():
            query &= Q(email__icontains=email.strip())
        if is_active is not None:
            query &= Q(is_active=is_active)
        if is_superuser is not None:
            query &= Q(is_superuser=is_superuser)
        if role_id is not None:
            query &= Q(roles__id=role_id)
        return query

    async def list_users(
        self,
        *,
        page: int,
        page_size: int,
        username: str = "",
        nickname: str = "",
        email: str = "",
        keyword: str = "",
        is_active: bool | None = None,
        is_superuser: bool | None = None,
        role_id: int | None = None,
    ) -> dict:
        search = self.build_search_query(
            username=username,
            nickname=nickname,
            email=email,
            keyword=keyword,
            is_active=is_active,
            is_superuser=is_superuser,
            role_id=role_id,
        )
        (total, user_objects), summary = await asyncio.gather(
            user_repository.list_users(
                page=page,
                page_size=page_size,
                search=search,
                distinct=role_id is not None,
            ),
            user_repository.get_user_summary(),
        )
        data = list(
            await asyncio.gather(
                *(obj.to_dict(m2m=True, exclude_fields=USER_RESPONSE_EXCLUDED_FIELDS) for obj in user_objects)
            )
        )

        return {
            "data": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": summary,
        }

    async def get_user_detail(self, user_id: int) -> dict:
        user_obj = await user_repository.get(user_id)
        if not user_obj:
            raise RecordNotFoundError("用户不存在")

        return await user_obj.to_dict(m2m=True, exclude_fields=USER_RESPONSE_EXCLUDED_FIELDS)

    async def create_user(self, user_in: UserCreate, *, actor: User) -> None:
        if user_in.email:
            existing_email_user = await user_repository.get_by_email(user_in.email)
            if existing_email_user:
                raise ValidationError("该邮箱地址已被使用")

        existing_username_user = await user_repository.get_by_username(user_in.username)
        if existing_username_user:
            raise ValidationError("该用户名已被使用")

        is_valid, message = validate_password_strength(user_in.password)
        if not is_valid:
            raise ValidationError(f"密码强度不足: {message}")

        payload = user_in.create_dict()
        role_ids = list(user_in.role_ids or [])
        if not user_in.is_superuser and not role_ids:
            default_role = await role_repository.get_by_name("普通用户")
            if not default_role:
                raise ValidationError("默认角色不存在，请先初始化基础角色")
            role_ids = [default_role.id]

        await admin_permission_service.ensure_can_create_user(
            actor=actor,
            is_superuser=bool(user_in.is_superuser),
            role_ids=role_ids,
        )

        payload["password"] = await asyncio.to_thread(get_password_hash, user_in.password)
        try:
            async with managed_transaction():
                new_user = await user_repository.create(payload)
                if role_ids:
                    await user_repository.assign_roles(new_user, role_ids)
        except IntegrityError as exc:
            if await user_repository.get_by_username(user_in.username):
                raise ValidationError("该用户名已被使用") from exc
            if user_in.email and await user_repository.get_by_email(user_in.email):
                raise ValidationError("该邮箱地址已被使用") from exc
            raise ValidationError("创建用户失败，存在冲突记录") from exc

    async def update_user(self, user_in: UserUpdate, *, actor: User) -> None:
        existing_user = await user_repository.get(user_in.id)
        if not existing_user:
            raise RecordNotFoundError("用户不存在")

        if user_in.email:
            email_user = await user_repository.get_by_email(user_in.email)
            if email_user and email_user.id != user_in.id:
                raise ValidationError("该邮箱地址已被其他用户使用")

        if user_in.username:
            username_user = await user_repository.get_by_username(user_in.username)
            if username_user and username_user.id != user_in.id:
                raise ValidationError("该用户名已被其他用户使用")

        update_data = user_in.update_dict()
        if actor.id == user_in.id and update_data.get("is_active") is False:
            raise ValidationError("不能禁用自己的账户")

        next_is_superuser = bool(update_data.get("is_superuser", existing_user.is_superuser))
        next_is_active = bool(update_data.get("is_active", existing_user.is_active))

        await admin_permission_service.ensure_can_update_user(
            actor=actor,
            target=existing_user,
            next_is_superuser=next_is_superuser,
            role_ids=user_in.role_ids,
        )
        # Reject any password key in UserUpdate (including "" or None) so it can never wipe passwords.
        if "password" in update_data:
            raise ValidationError("请使用重置密码接口修改用户密码")

        loses_active_superuser = (
            existing_user.is_superuser
            and existing_user.is_active
            and (not next_is_superuser or not next_is_active)
        )
        roles_changed = False
        if user_in.role_ids is not None:
            if getattr(Tortoise, "_inited", False):
                current_role_ids = set(
                    await Role.filter(user_roles__id=existing_user.id).values_list("id", flat=True)
                )
                roles_changed = current_role_ids != {int(role_id) for role_id in user_in.role_ids}
            else:
                roles_changed = True
        should_invalidate_sessions = (
            (existing_user.is_active and not next_is_active)
            or (existing_user.is_superuser and not next_is_superuser)
            or roles_changed
        )

        try:
            async with (_get_superuser_mutation_lock() if loses_active_superuser else nullcontext()):
                async with managed_transaction():
                    if loses_active_superuser and getattr(Tortoise, "_inited", False):
                        if _supports_row_for_update():
                            locked_ids = await (
                                User.filter(is_superuser=True, is_active=True)
                                .select_for_update()
                                .values_list("id", flat=True)
                            )
                            active_superuser_count = len(locked_ids)
                        else:
                            active_superuser_count = await user_repository.count_active_superusers()
                        if active_superuser_count <= 1:
                            raise ValidationError("不能降级或禁用最后一个活跃的超级管理员账户")

                    user = existing_user
                    if update_data:
                        user = await user_repository.update(user_in.id, update_data)
                        if not user:
                            raise RecordNotFoundError("用户不存在或更新失败")

                    if user_in.role_ids is not None:
                        await user_repository.assign_roles(user, user_in.role_ids)

                    if should_invalidate_sessions:
                        await user_repository.invalidate_sessions(user_in.id)
        except IntegrityError as exc:
            raise ValidationError("用户名或邮箱已被其他用户使用") from exc

        await invalidate_user_cache(user_in.id)

    async def delete_user(self, *, user_id: int, actor: User) -> None:
        if actor.id == user_id:
            raise ValidationError("不能删除自己的账户")

        user_to_delete = await user_repository.get(user_id)
        if not user_to_delete:
            raise RecordNotFoundError("要删除的用户不存在")

        await admin_permission_service.ensure_can_manage_user(actor=actor, target=user_to_delete, action="删除")

        async with (_get_superuser_mutation_lock() if user_to_delete.is_superuser else nullcontext()):
            async with managed_transaction():
                if user_to_delete.is_superuser:
                    if _supports_row_for_update():
                        locked_superusers = await (
                            User.filter(is_superuser=True)
                            .select_for_update()
                            .values("id", "is_active")
                        )
                        active_superusers = sum(1 for row in locked_superusers if row.get("is_active"))
                        total_superusers = len(locked_superusers)
                    else:
                        active_superusers = await user_repository.count_active_superusers()
                        total_superusers = await user_repository.count_superusers()
                    if user_to_delete.is_active and active_superusers <= 1:
                        raise ValidationError("不能删除最后一个活跃的超级管理员账户")
                    if total_superusers <= 1:
                        raise ValidationError("不能删除最后一个超级管理员账户")
                await user_repository.remove(user_id)

        await invalidate_user_cache(user_id)

    async def reset_user_password(self, payload: ResetPasswordRequest, *, actor: User) -> None:
        if actor.id == payload.user_id:
            raise ValidationError("不能通过用户管理重置当前登录账户密码，请前往个人中心验证原密码后修改")
        user_obj = await user_repository.get(payload.user_id)
        if not user_obj:
            raise RecordNotFoundError("用户不存在")
        if user_obj.is_superuser:
            raise ValidationError("不允许重置超级管理员密码")
        await admin_permission_service.ensure_can_manage_user(actor=actor, target=user_obj, action="重置密码")
        if user_obj.password and await asyncio.to_thread(verify_password, payload.new_password, user_obj.password):
            raise ValidationError("新密码不能与当前密码相同")

        is_valid, message = validate_password_strength(payload.new_password)
        if not is_valid:
            raise ValidationError(f"密码强度不足: {message}")

        new_hash = await asyncio.to_thread(get_password_hash, payload.new_password)
        async with managed_transaction():
            user_obj.password = new_hash
            user_obj.session_version += 1
            user_obj.refresh_token_jti = None
            if isinstance(user_obj, User):
                await user_obj.save(update_fields=["password", "session_version", "refresh_token_jti", "updated_at"])
            else:
                await user_obj.save()

        await invalidate_user_cache(payload.user_id)


user_admin_service = UserAdminService()

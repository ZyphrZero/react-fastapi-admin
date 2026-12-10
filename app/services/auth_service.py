from __future__ import annotations

import asyncio
import re
import secrets

import jwt
from tortoise import Tortoise
from tortoise.exceptions import IntegrityError
from tortoise.expressions import F

from app.core.exceptions import AuthenticationError, AuthorizationError, ValidationError
from app.core.navigation import ASSIGNABLE_MENU_PATHS, get_system_menu_tree
from app.core.overview import get_platform_overview
from app.core.transactions import managed_transaction
from app.core.user_cache import invalidate_user_cache
from app.models.admin import Api, AuditLog, User
from app.repositories import api_repository, role_repository, user_repository
from app.schemas.login import CredentialsSchema, JWTOut, RegisterSchema
from app.schemas.users import ProfileUpdate, UpdatePassword
from app.settings import settings
from app.utils.datetime_utils import app_now
from app.utils.jwt_utils import create_access_token, create_refresh_token, decode_token
from app.utils.password import get_password_hash, validate_password_strength, verify_password

USER_RESPONSE_EXCLUDED_FIELDS = ["password", "session_version", "refresh_token_jti"]
SELF_USER_RESPONSE_EXCLUDED_FIELDS = ["id", "password", "session_version", "refresh_token_jti"]
REGISTER_USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,19}$")
DEFAULT_REGISTERED_ROLE_NAME = "普通用户"
_DUMMY_PASSWORD_HASH = get_password_hash("Timing-Guard-Dummy-P@ssw0rd-1!")


class AuthService:
    async def build_token_pair(
        self,
        user: User,
        *,
        expected_jti: str | None = None,
        invalidate_cache: bool = True,
    ) -> dict:
        refresh_token_jti = secrets.token_hex(16)
        if expected_jti is not None and getattr(Tortoise, "_inited", False) and isinstance(user, User):
            # Atomic compare-and-swap rotation prevents concurrent reuse of a single-use refresh token.
            rotated = await User.filter(
                id=user.id,
                is_active=True,
                session_version=user.session_version,
                refresh_token_jti=expected_jti,
            ).update(refresh_token_jti=refresh_token_jti, updated_at=app_now())
            if rotated != 1:
                raise AuthenticationError("刷新令牌已失效，请重新登录")
            user.refresh_token_jti = refresh_token_jti
        else:
            user.refresh_token_jti = refresh_token_jti
            await user.save(update_fields=["refresh_token_jti", "updated_at"])

        if invalidate_cache:
            await invalidate_user_cache(user.id)

        return JWTOut(
            access_token=create_access_token(
                user_id=user.id,
                username=user.username,
                is_superuser=user.is_superuser,
                session_version=user.session_version,
            ),
            refresh_token=create_refresh_token(
                user_id=user.id,
                session_version=user.session_version,
                refresh_token_jti=refresh_token_jti,
            ),
            username=user.username,
        ).model_dump()

    async def login(self, credentials: CredentialsSchema) -> dict:
        user = await user_repository.get_by_username(credentials.username)
        if not user or not user.password:
            # Equalize timing for missing users to reduce username enumeration via response latency.
            await asyncio.to_thread(verify_password, credentials.password, _DUMMY_PASSWORD_HASH)
            raise ValidationError("用户名或密码错误")

        password_ok = await asyncio.to_thread(verify_password, credentials.password, user.password)
        if not password_ok:
            raise ValidationError("用户名或密码错误")

        if not user.is_active:
            raise ValidationError("用户已被禁用")

        await user_repository.update_last_login(user.id)
        return await self.build_token_pair(user)

    async def register(self, payload: RegisterSchema) -> dict:
        if not settings.REGISTRATION_ENABLED:
            raise AuthorizationError("已关闭注册通道")

        username = payload.username.strip()
        if not REGISTER_USERNAME_PATTERN.match(username):
            raise ValidationError("用户名需为 3-20 位字母、数字、点、下划线或短横线，并以字母或数字开头")

        nickname = (payload.nickname or "").strip() or username
        if len(nickname) > 30:
            raise ValidationError("昵称长度不能超过 30 个字符")

        is_valid, message = validate_password_strength(payload.password)
        if not is_valid:
            raise ValidationError(f"密码强度不足: {message}")

        existing_user = await user_repository.get_by_username(username)
        if existing_user:
            raise ValidationError("该用户名已被使用")

        default_role = await role_repository.get_by_name(DEFAULT_REGISTERED_ROLE_NAME)
        if not default_role:
            raise ValidationError("默认角色不存在，请联系管理员初始化基础角色")

        password_hash = await asyncio.to_thread(get_password_hash, payload.password)

        try:
            async with managed_transaction():
                new_user = await user_repository.create(
                    {
                        "username": username,
                        "nickname": nickname,
                        "email": None,
                        "phone": None,
                        "password": password_hash,
                        "is_active": True,
                        "is_superuser": False,
                        "last_login": app_now(),
                    }
                )
                await user_repository.assign_roles(new_user, [default_role.id])
                token_pair = await self.build_token_pair(new_user, invalidate_cache=False)
        except IntegrityError as exc:
            if await user_repository.get_by_username(username):
                raise ValidationError("该用户名已被使用") from exc
            raise ValidationError("注册失败，请稍后重试") from exc

        await invalidate_user_cache(new_user.id)
        return token_pair

    async def refresh_access_token(self, refresh_token: str) -> dict:
        try:
            decoded = decode_token(refresh_token, expected_type="refresh")
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("刷新令牌已过期") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError("无效的刷新令牌") from exc

        user_id = decoded.get("user_id")
        if not user_id:
            raise AuthenticationError("刷新令牌中缺少用户标识")
        session_version = decoded.get("session_version")
        if session_version is None:
            raise AuthenticationError("刷新令牌中缺少会话版本")
        refresh_token_jti = decoded.get("jti")
        if not refresh_token_jti:
            raise AuthenticationError("刷新令牌中缺少令牌标识")

        user = await self.get_current_user(user_id)
        if not user.is_active:
            raise AuthenticationError("用户已被禁用")
        if user.session_version != int(session_version):
            raise AuthenticationError("登录状态已失效，请重新登录")
        if user.refresh_token_jti != refresh_token_jti:
            raise AuthenticationError("刷新令牌已失效，请重新登录")
        return await self.build_token_pair(user, expected_jti=refresh_token_jti)

    async def get_current_user(self, user_id: int) -> User:
        if not user_id:
            raise AuthenticationError("用户ID不存在")

        user = await user_repository.get(user_id)
        if not user:
            raise AuthenticationError("用户不存在")

        return user

    async def _ensure_user_uuid(self, user: User) -> User:
        current_uid = getattr(user, "uuid", None)
        if current_uid and len(str(current_uid)) <= 16:
            return user
        fresh_user = await user_repository.get(user.id)
        if not fresh_user:
            return user
        if not fresh_user.uuid or len(str(fresh_user.uuid)) > 16:
            fresh_user.uuid = await user_repository.allocate_unique_uuid()
            await fresh_user.save(update_fields=["uuid", "updated_at"])
            await invalidate_user_cache(fresh_user.id)
        return fresh_user

    async def get_current_user_info(self, current_user: User) -> dict:
        target_user = await self._ensure_user_uuid(current_user) if isinstance(current_user, User) else current_user
        return await target_user.to_dict(exclude_fields=SELF_USER_RESPONSE_EXCLUDED_FIELDS)

    async def get_profile_overview(self, current_user: User) -> dict:
        fresh_user = await user_repository.get(current_user.id)
        target_user = await self._ensure_user_uuid(fresh_user or current_user)
        user_dict = await target_user.to_dict(exclude_fields=SELF_USER_RESPONSE_EXCLUDED_FIELDS)
        role_objs = await target_user.roles.all().order_by("id")
        roles = [{"name": r.name, "desc": r.desc or ""} for r in role_objs]

        if target_user.is_superuser:
            menu_count = len(ASSIGNABLE_MENU_PATHS)
            api_count = await Api.all().count()
            scope_label = "超级管理员（全量系统权限）"
        else:
            bundle = await role_repository.list_permissions_for_user(target_user.id)
            menu_count = len(bundle["menu_paths"] or ["/dashboard"])
            api_count = len(bundle["api_ids"])
            scope_label = "按绑定角色聚合授权"

        recent_rows = (
            await AuditLog.filter(user_id=target_user.id, is_deleted=False)
            .order_by("-created_at", "-id")
            .limit(10)
            .values(
                "request_id",
                "module",
                "summary",
                "operation_type",
                "method",
                "path",
                "status",
                "response_time",
                "error_msg",
                "ip_address",
                "created_at",
            )
        )
        recent_activities = [
            {
                **row,
                "created_at": (
                    row["created_at"].strftime(settings.DATETIME_FORMAT)
                    if hasattr(row.get("created_at"), "strftime")
                    else row.get("created_at")
                ),
            }
            for row in recent_rows
        ]

        return {
            "user": {**user_dict, "roles": roles},
            "roles": roles,
            "permission_summary": {
                "is_superuser": bool(target_user.is_superuser),
                "role_count": len(roles),
                "menu_count": menu_count,
                "api_count": api_count,
                "scope_label": scope_label,
            },
            "recent_activities": recent_activities,
        }

    async def get_current_user_menu(self, current_user: User) -> list[dict]:
        if current_user.is_superuser:
            return get_system_menu_tree(is_superuser=True)

        permission_bundle = await role_repository.list_permissions_for_user(current_user.id)
        allowed_menu_paths = set(permission_bundle["menu_paths"] or ["/dashboard"])
        return get_system_menu_tree(
            is_superuser=False,
            allowed_menu_paths=allowed_menu_paths,
        )

    async def get_current_user_api_permissions(self, current_user: User) -> list[str]:
        if not current_user.is_superuser:
            permission_bundle = await role_repository.list_permissions_for_user(current_user.id)
            return await api_repository.list_permission_keys_by_ids(permission_bundle["api_ids"])

        return await api_repository.list_permission_keys()

    async def get_platform_overview(self, current_user: User | None = None) -> dict:
        return await get_platform_overview(current_user)

    async def update_current_user_password(self, current_user: User, payload: UpdatePassword) -> None:
        # Cached user instances omit password hash, so reload from DB before verifying/updating.
        user = await user_repository.get(current_user.id)
        if not user:
            raise AuthenticationError("用户不存在或已被删除")

        if not user.password or not await asyncio.to_thread(verify_password, payload.old_password, user.password):
            raise ValidationError("旧密码验证错误")
        if await asyncio.to_thread(verify_password, payload.new_password, user.password):
            raise ValidationError("新密码不能与当前密码相同")

        is_valid, message = validate_password_strength(payload.new_password)
        if not is_valid:
            raise ValidationError(f"密码强度不足: {message}")

        new_hash = await asyncio.to_thread(get_password_hash, payload.new_password)
        if getattr(Tortoise, "_inited", False) and isinstance(user, User):
            await User.filter(id=user.id).update(
                password=new_hash,
                session_version=F("session_version") + 1,
                refresh_token_jti=None,
                updated_at=app_now(),
            )
        else:
            user.password = new_hash
            user.session_version += 1
            user.refresh_token_jti = None
            await user.save(update_fields=["password", "session_version", "refresh_token_jti", "updated_at"])
        await invalidate_user_cache(user.id)

    async def update_current_user_profile(self, current_user: User, payload: ProfileUpdate) -> None:
        if payload.email and payload.email != current_user.email:
            existing_user = await user_repository.get_by_email(payload.email)
            if existing_user and existing_user.id != current_user.id:
                raise ValidationError("该邮箱地址已被其他用户使用")

        update_data = payload.update_dict()
        if not update_data:
            return

        storage_settings: dict | None = None
        if "avatar" in update_data:
            from app.controllers.upload import upload_controller
            from app.services.system_setting_service import system_setting_service

            if getattr(Tortoise, "_inited", False):
                storage_settings = await system_setting_service.get_runtime_storage_settings()
            else:
                storage_settings = system_setting_service.build_default_storage_payload()
            next_avatar = str(update_data.get("avatar") or "").strip()
            if next_avatar and not upload_controller.is_managed_category_url(next_avatar, storage_settings, "avatar"):
                raise ValidationError("头像地址必须为系统托管的头像资源链接")

        # Reload and save explicit fields so a cached User (password=None) can never wipe credentials.
        user = await user_repository.get(current_user.id)
        if not user:
            raise AuthenticationError("用户不存在或已被删除")

        previous_avatar = str(getattr(user, "avatar", None) or "").strip()

        updated_fields: list[str] = []
        for key, value in update_data.items():
            if not hasattr(user, key):
                continue

            field = user._meta.fields_map.get(key)
            if field and value is None and not field.null:
                continue
            setattr(user, key, value)
            updated_fields.append(key)

        if not updated_fields:
            return

        try:
            await user.save(update_fields=[*updated_fields, "updated_at"])
        except IntegrityError as exc:
            raise ValidationError("该邮箱地址已被其他用户使用") from exc

        if (
            "avatar" in updated_fields
            and storage_settings is not None
            and previous_avatar
            and previous_avatar != str(getattr(user, "avatar", None) or "").strip()
            and getattr(Tortoise, "_inited", False)
        ):
            try:
                if await User.filter(avatar=previous_avatar).count() == 0:
                    from app.controllers.upload import upload_controller

                    await upload_controller.delete_scoped_file(previous_avatar, storage_settings, "avatar")
            except Exception:
                pass

        await invalidate_user_cache(user.id)

    async def logout(self, current_user: User) -> None:
        if getattr(Tortoise, "_inited", False) and isinstance(current_user, User):
            await User.filter(id=current_user.id).update(
                session_version=F("session_version") + 1,
                refresh_token_jti=None,
                updated_at=app_now(),
            )
            current_user.session_version += 1
            current_user.refresh_token_jti = None
        else:
            current_user.session_version += 1
            current_user.refresh_token_jti = None
            await current_user.save(update_fields=["session_version", "refresh_token_jti", "updated_at"])
        await invalidate_user_cache(current_user.id)


auth_service = AuthService()

import ipaddress
import time
from typing import Annotated, Optional, Set

import jwt
from fastapi import Depends, Query, Request, Security
from fastapi.routing import get_route_path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from tortoise.exceptions import DoesNotExist, IntegrityError
from tortoise.expressions import F

from app.core.ctx import CTX_USER_ID, CTX_USER_NAME
from app.core.exceptions import AuthenticationError, AuthorizationError, RateLimitError
from app.core.user_cache import load_authed_user
from app.models import RateLimitBucket, User
from app.repositories import api_repository, role_repository
from app.settings import settings
from app.utils.jwt_utils import decode_token
from app.utils.log_control import logger
from app.utils.redis_utils import get_common_redis_client


def bind_user_context(user: User) -> None:
    """Bind authenticated user identity into contextvars for logging and downstream helpers."""
    CTX_USER_ID.set(user.id)
    CTX_USER_NAME.set(user.username)


class AuthControl:
    """Authentication controller."""

    # Load the IP allowlist from the current settings.
    _bearer_scheme = HTTPBearer(auto_error=False)
    _ip_whitelist: Set[str] = set(settings.ip_whitelist)
    _trusted_proxy_ips: Set[str] = set(settings.trusted_proxy_ips)
    _trust_proxy_headers: bool = settings.TRUST_PROXY_HEADERS
    _last_rate_limit_cleanup: float = 0.0

    @classmethod
    async def initialize(cls):
        """Reload allowlist and trusted proxy settings without wiping active rate-limit counters."""
        cls._ip_whitelist = set(settings.ip_whitelist)
        cls._trusted_proxy_ips = set(settings.trusted_proxy_ips)
        cls._trust_proxy_headers = settings.TRUST_PROXY_HEADERS

    @classmethod
    async def _clear_expired_data(cls, current_time: int) -> None:
        """Clear expired rate-limit data."""
        await RateLimitBucket.filter(expires_at__lt=current_time).delete()

    @classmethod
    async def _increment_redis_rate_limit(cls, bucket_key: str, ttl_seconds: int) -> int | None:
        if not settings.REDIS_ENABLED:
            return None
        try:
            client = get_common_redis_client()
            if client._redis is None:
                await client.connect()
            full_key = client._get_key(f"ratelimit:{bucket_key}")
            count = int(await client._redis.incr(full_key))
            if count == 1:
                await client._redis.expire(full_key, ttl_seconds)
            return count
        except Exception as exc:
            logger.warning(f"Redis 限流计数失败，回退数据库计数: {exc}")
            return None

    @classmethod
    async def _increment_db_rate_limit(cls, bucket_key: str, expires_at: int) -> int:
        updated = await RateLimitBucket.filter(bucket_key=bucket_key).update(
            count=F("count") + 1,
            expires_at=expires_at,
        )
        if not updated:
            try:
                entry = await RateLimitBucket.create(bucket_key=bucket_key, count=1, expires_at=expires_at)
                return int(entry.count)
            except IntegrityError:
                await RateLimitBucket.filter(bucket_key=bucket_key).update(
                    count=F("count") + 1,
                    expires_at=expires_at,
                )

        try:
            entry = await RateLimitBucket.get(bucket_key=bucket_key)
            return int(entry.count)
        except DoesNotExist:
            return 1

    @classmethod
    async def enforce_rate_limit(
        cls,
        key: str,
        *,
        max_requests: int | None = None,
        window_seconds: int | None = None,
    ) -> None:
        """
        Enforce request rate limiting using Redis (when enabled) or race-safe DB buckets.
        """
        if not settings.RATE_LIMIT_ENABLED:
            return

        current_time = int(time.time())
        effective_max = max_requests if max_requests is not None else settings.RATE_LIMIT_MAX_REQUESTS
        time_window = max(1, window_seconds if window_seconds is not None else settings.RATE_LIMIT_WINDOW_SECONDS)
        bucket = current_time // time_window
        bucket_key = f"{key}:{bucket}"
        expires_at = (bucket + 2) * time_window

        count = await cls._increment_redis_rate_limit(bucket_key, ttl_seconds=time_window * 2)
        if count is None:
            count = await cls._increment_db_rate_limit(bucket_key, expires_at)
            now_mono = time.monotonic()
            if now_mono - cls._last_rate_limit_cleanup >= max(time_window, 60):
                cls._last_rate_limit_cleanup = now_mono
                try:
                    await cls._clear_expired_data(current_time)
                except Exception as exc:
                    logger.warning(f"清理过期限流桶失败（忽略）: {exc}")

        if count > effective_max:
            raise RateLimitError("请求过于频繁，请稍后再试")

    @staticmethod
    def _is_ip_in_set(candidate: str, allowed_entries: Set[str]) -> bool:
        if candidate in allowed_entries:
            return True
        try:
            addr = ipaddress.ip_address(candidate)
        except ValueError:
            return False
        for entry in allowed_entries:
            if "/" in entry:
                try:
                    if addr in ipaddress.ip_network(entry, strict=False):
                        return True
                except ValueError:
                    continue
        return False

    @staticmethod
    def _parse_valid_ip(raw_ip: str) -> str | None:
        cleaned = (raw_ip or "").strip()
        if not cleaned:
            return None
        try:
            return str(ipaddress.ip_address(cleaned))
        except ValueError:
            return None

    @classmethod
    def check_ip_whitelist(cls, client_ip: str) -> bool:
        """Return whether the IP is allowed. An empty allowlist means allow all."""
        if not cls._ip_whitelist:
            return True
        return cls._is_ip_in_set(client_ip, cls._ip_whitelist)

    @classmethod
    def _get_client_ip(cls, request: Optional[Request]) -> str:
        """Return the client IP address using right-to-left trusted-proxy parsing."""
        if not request or not request.client:
            return "0.0.0.0"

        direct_ip = request.client.host
        if not cls._trust_proxy_headers:
            return direct_ip
        if cls._trusted_proxy_ips and not cls._is_ip_in_set(direct_ip, cls._trusted_proxy_ips):
            return direct_ip

        x_forwarded_for = request.headers.get("x-forwarded-for", "")
        if x_forwarded_for:
            # Reverse proxies append real client IPs on the right; walk right-to-left skipping trusted proxies.
            hops = [part.strip() for part in x_forwarded_for.split(",") if part.strip()]
            for hop in reversed(hops):
                parsed = cls._parse_valid_ip(hop)
                if parsed is None:
                    continue
                if cls._trusted_proxy_ips and cls._is_ip_in_set(parsed, cls._trusted_proxy_ips):
                    continue
                return parsed

        x_real_ip = cls._parse_valid_ip(request.headers.get("x-real-ip", ""))
        if x_real_ip:
            return x_real_ip

        return direct_ip

    @classmethod
    def get_client_ip(cls, request: Optional[Request]) -> str:
        return cls._get_client_ip(request)

    @classmethod
    def extract_bearer_token(cls, authorization: str) -> str:
        if not authorization:
            raise AuthenticationError("缺少 Authorization 请求头")

        scheme, _, credentials = authorization.partition(" ")
        if scheme.lower() != "bearer" or not credentials:
            raise AuthenticationError("Authorization 请求头格式必须为 Bearer <token>")

        return credentials.strip()

    @classmethod
    def _validate_access_token(cls, token: str) -> dict:
        """
        Validate a JWT access token and return the decoded payload.
        :param token: JWT token.
        :return: Decoded payload.
        :raises AuthenticationError: Raised when the token is invalid.
        """
        try:
            decode_data = decode_token(token, expected_type="access")
            if not decode_data.get("user_id"):
                raise AuthenticationError("Token中缺少用户标识")
            if decode_data.get("session_version") is None:
                raise AuthenticationError("Token中缺少会话版本")
            return decode_data

        # Handle the most specific exceptions first, then the generic token error.
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("登录已过期")
        except jwt.InvalidAlgorithmError:
            raise AuthenticationError("无效的签名算法")
        except jwt.InvalidAudienceError:
            raise AuthenticationError("无效的Token受众")
        except jwt.InvalidIssuerError:
            raise AuthenticationError("无效的Token签发者")
        except jwt.InvalidTokenError:
            raise AuthenticationError("无效的Token")

    @classmethod
    async def is_authed(
        cls,
        request: Request,
        _credentials: HTTPAuthorizationCredentials | None = Security(_bearer_scheme),
    ) -> User:
        """
        Main authentication entrypoint.
        :param request: Request object.
        :return: Authenticated user.
        """
        try:
            client_ip = cls._get_client_ip(request)
            if not cls.check_ip_whitelist(client_ip):
                raise AuthorizationError("IP地址未授权访问")

            if isinstance(_credentials, HTTPAuthorizationCredentials):
                token = cls.extract_bearer_token(f"{_credentials.scheme} {_credentials.credentials}")
            elif _credentials is not None:
                token = cls.extract_bearer_token(str(_credentials))
            else:
                authorization = request.headers.get("authorization", "")
                token = cls.extract_bearer_token(authorization)

            payload = cls._validate_access_token(token)
            user_id = int(payload["user_id"])
            session_version = int(payload["session_version"])

            user = await load_authed_user(user_id)
            if not user:
                raise AuthenticationError("用户不存在或已被删除")
            if not user.is_active:
                raise AuthorizationError("用户已被禁用")
            if user.session_version != session_version:
                raise AuthenticationError("登录状态已失效，请重新登录")

            await cls.enforce_rate_limit(f"{client_ip}:{user_id}")
            request.state.current_user = user
            bind_user_context(user)
            return user

        except (AuthenticationError, AuthorizationError, RateLimitError):
            raise
        except Exception as exc:
            logger.exception(f"认证过程发生未预期异常: {exc}")
            raise AuthenticationError("认证失败，请重新登录")


class PermissionControl:
    """Permission controller based on role-aggregated API permissions."""

    @classmethod
    def resolve_route_path(cls, request: Request) -> str:
        # FastAPI 0.165+ keeps scope["route"] as the unprefixed leaf APIRoute when mounted via include_router.
        fastapi_scope = request.scope.get("fastapi")
        effective_context = fastapi_scope.get("effective_route_context") if isinstance(fastapi_scope, dict) else None
        effective_path = getattr(effective_context, "path_format", None)
        if effective_path:
            return effective_path

        route = request.scope.get("route")
        app = request.scope.get("app")
        if app is not None and hasattr(app, "routes"):
            route_path = get_route_path(request.scope)
            for candidate in api_repository.get_cached_app_routes(app):
                if (
                    route is not None
                    and candidate.original_route is route
                    and candidate.path_regex
                    and candidate.path_regex.match(route_path)
                    and request.method in (candidate.methods or ())
                    and candidate.path_format
                ):
                    return candidate.path_format

        return getattr(route, "path_format", None) or request.url.path

    @classmethod
    def build_permission_code(cls, request: Request) -> str:
        return f"{request.method.lower()}{cls.resolve_route_path(request)}"

    @classmethod
    async def has_permission(cls, request: Request, current_user: User = Depends(AuthControl.is_authed)) -> None:
        """
        Check API permissions after role aggregation.
        :param request: Request object.
        :param current_user: Current user.
        """
        if current_user.is_superuser:
            return

        permission_bundle = await role_repository.list_permissions_for_user(current_user.id)
        permission_keys = set(await api_repository.list_permission_keys_by_ids(permission_bundle["api_ids"]))
        current_permission = cls.build_permission_code(request)
        if current_permission in permission_keys:
            return

        raise AuthorizationError(f"权限不足 - 方法:{request.method} 路径:{cls.resolve_route_path(request)}")

    @classmethod
    async def check_permission_by_code(cls, current_user: User, permission_code: str) -> bool:
        if current_user.is_superuser:
            return True

        permission_bundle = await role_repository.list_permissions_for_user(current_user.id)
        permission_keys = set(await api_repository.list_permission_keys_by_ids(permission_bundle["api_ids"]))
        return permission_code in permission_keys


async def get_page_params(
    page: int = Query(1, description="页码", ge=1),
    page_size: int = Query(10, description="每页数量", ge=1, le=100),
) -> dict[str, int]:
    """
    Pagination dependency used by list endpoints.
    :param page: Page number, starting at 1.
    :param page_size: Page size, up to 100.
    :return: Pagination parameter dictionary.
    """
    return {"page": page, "page_size": page_size}


CurrentUser = Annotated[User, Depends(AuthControl.is_authed)]
RequirePermission = Depends(PermissionControl.has_permission)

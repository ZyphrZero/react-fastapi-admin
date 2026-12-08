import time
from typing import Annotated, Optional, Set

import jwt
from fastapi import Depends, Query, Request, Security
from fastapi.routing import get_route_path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from tortoise.expressions import F

from app.core.ctx import CTX_USER_ID, CTX_USER_NAME
from app.core.exceptions import AuthenticationError, AuthorizationError, RateLimitError
from app.core.user_cache import load_authed_user
from app.models import RateLimitBucket, User
from app.repositories import api_repository, role_repository
from app.settings import settings
from app.utils.jwt_utils import decode_token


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

    @classmethod
    async def initialize(cls):
        """Initialize the authentication controller."""
        # Reload allowlist configuration.
        cls._ip_whitelist = set(settings.ip_whitelist)
        cls._trusted_proxy_ips = set(settings.trusted_proxy_ips)
        cls._trust_proxy_headers = settings.TRUST_PROXY_HEADERS
        await RateLimitBucket.all().delete()

    @classmethod
    async def _clear_expired_data(cls, current_time: int) -> None:
        """Clear expired rate-limit data."""
        await RateLimitBucket.filter(expires_at__lt=current_time).delete()

    @classmethod
    async def enforce_rate_limit(cls, key: str) -> None:
        """
        Enforce request rate limiting.
        :param key: Rate-limit bucket key.
        """
        if not settings.RATE_LIMIT_ENABLED:
            return

        current_time = int(time.time())
        max_requests = settings.RATE_LIMIT_MAX_REQUESTS
        time_window = settings.RATE_LIMIT_WINDOW_SECONDS
        bucket = current_time // time_window
        bucket_key = f"{key}:{bucket}"
        expires_at = (bucket + 2) * time_window

        entry, created = await RateLimitBucket.get_or_create(
            bucket_key=bucket_key,
            defaults={"count": 1, "expires_at": expires_at},
        )
        if not created:
            await RateLimitBucket.filter(id=entry.id).update(count=F("count") + 1, expires_at=expires_at)
            entry = await RateLimitBucket.get(id=entry.id)

        if entry.count > max_requests:
            raise RateLimitError("请求过于频繁，请稍后再试")

        if current_time % max(time_window, 30) == 0:
            await cls._clear_expired_data(current_time)

    @classmethod
    def check_ip_whitelist(cls, client_ip: str) -> bool:
        """Return whether the IP is allowed. An empty allowlist means allow all."""
        if not cls._ip_whitelist:
            return True
        return client_ip in cls._ip_whitelist

    @classmethod
    def _get_client_ip(cls, request: Optional[Request]) -> str:
        """Return the client IP address."""
        if not request or not request.client:
            return "0.0.0.0"

        direct_ip = request.client.host
        if not cls._trust_proxy_headers:
            return direct_ip
        if cls._trusted_proxy_ips and direct_ip not in cls._trusted_proxy_ips:
            return direct_ip

        x_forwarded_for = request.headers.get("x-forwarded-for", "")
        if x_forwarded_for:
            client_ip = x_forwarded_for.split(",")[0].strip()
            if client_ip:
                return client_ip

        x_real_ip = request.headers.get("x-real-ip", "").strip()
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
        except Exception as e:
            raise AuthenticationError(f"认证失败: {repr(e)}")


class PermissionControl:
    """Permission controller based on role-aggregated API permissions."""

    @classmethod
    def resolve_route_path(cls, request: Request) -> str:
        # FastAPI 0.165+ keeps scope["route"] as the unprefixed leaf APIRoute when mounted via include_router.
        fastapi_scope = request.scope.get("fastapi")
        effective_context = (
            fastapi_scope.get("effective_route_context") if isinstance(fastapi_scope, dict) else None
        )
        effective_path = getattr(effective_context, "path_format", None)
        if effective_path:
            return effective_path

        route = request.scope.get("route")
        app = request.scope.get("app")
        if app is not None and hasattr(app, "routes"):
            route_path = get_route_path(request.scope)
            for candidate in api_repository.iter_api_routes(app.routes):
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

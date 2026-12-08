import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import jwt
from fastapi import APIRouter, FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.dependency import AuthControl, PermissionControl
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.middlewares import HttpAuditLogMiddleware
from app.settings import settings
from app.services.auth_service import auth_service
from app.utils.jwt_utils import JWT_TOKEN_AUDIENCE, JWT_TOKEN_ISSUER, create_access_token, create_refresh_token


class DummyUser:
    def __init__(
        self,
        *,
        user_id: int = 1,
        session_version: int = 0,
        is_active: bool = True,
        is_superuser: bool = True,
        refresh_token_jti: str | None = None,
    ) -> None:
        self.id = user_id
        self.username = "admin"
        self.is_superuser = is_superuser
        self.is_active = is_active
        self.session_version = session_version
        self.refresh_token_jti = refresh_token_jti

    async def save(self, *args, **kwargs) -> None:
        return None


def make_request() -> Request:
    return make_route_request()


def make_route_request(
    *,
    method: str = "GET",
    path: str = "/api/v1/base/userinfo",
    path_format: str | None = None,
    headers: list[tuple[bytes, bytes]] | None = None,
    client: tuple[str, int] = ("127.0.0.1", 12345),
) -> Request:
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": b"",
        "headers": headers or [],
        "client": client,
        "route": SimpleNamespace(path_format=path_format or path),
    }
    return Request(scope, receive)


class AuthServiceRefreshTokenTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_refresh_token_round_trip_succeeds(self) -> None:
        user = DummyUser(session_version=3, refresh_token_jti="refresh-jti-1")
        refresh_token = create_refresh_token(
            user_id=user.id,
            session_version=user.session_version,
            refresh_token_jti=user.refresh_token_jti,
        )

        with patch("app.services.auth_service.user_repository.get", new=AsyncMock(return_value=user)):
            tokens = await auth_service.refresh_access_token(refresh_token)

        self.assertIn("access_token", tokens)
        self.assertIn("refresh_token", tokens)

    async def test_refresh_token_rejected_after_session_version_change(self) -> None:
        user = DummyUser(session_version=4, refresh_token_jti="refresh-jti-2")
        stale_refresh_token = create_refresh_token(
            user_id=user.id,
            session_version=3,
            refresh_token_jti=user.refresh_token_jti,
        )

        with patch("app.services.auth_service.user_repository.get", new=AsyncMock(return_value=user)):
            with self.assertRaisesRegex(AuthenticationError, "登录状态已失效"):
                await auth_service.refresh_access_token(stale_refresh_token)

    async def test_refresh_token_is_single_use_after_rotation(self) -> None:
        user = DummyUser(session_version=3, refresh_token_jti="refresh-jti-3")
        stale_refresh_token = create_refresh_token(
            user_id=user.id,
            session_version=user.session_version,
            refresh_token_jti=user.refresh_token_jti,
        )

        with patch("app.services.auth_service.user_repository.get", new=AsyncMock(return_value=user)):
            refreshed_tokens = await auth_service.refresh_access_token(stale_refresh_token)

            self.assertNotEqual(user.refresh_token_jti, "refresh-jti-3")
            self.assertIn("refresh_token", refreshed_tokens)

            with self.assertRaisesRegex(AuthenticationError, "刷新令牌已失效"):
                await auth_service.refresh_access_token(stale_refresh_token)

    async def test_get_current_user_menu_for_normal_user_excludes_admin_pages(self) -> None:
        user = DummyUser(is_superuser=False)

        with patch(
            "app.services.auth_service.role_repository.list_permissions_for_user",
            new=AsyncMock(return_value={"menu_paths": ["/dashboard"], "api_ids": []}),
        ):
            menu = await auth_service.get_current_user_menu(user)

        self.assertEqual([item["path"] for item in menu], ["/dashboard"])

    async def test_get_current_user_menu_for_superuser_keeps_admin_pages(self) -> None:
        user = DummyUser(is_superuser=True)

        menu = await auth_service.get_current_user_menu(user)

        self.assertIn("/dashboard", [item["path"] for item in menu])
        self.assertIn("/system", [item["path"] for item in menu])

    async def test_get_current_user_api_permissions_for_role_user_uses_role_bindings(self) -> None:
        user = DummyUser(is_superuser=False)

        with (
            patch(
                "app.services.auth_service.role_repository.list_permissions_for_user",
                new=AsyncMock(return_value={"menu_paths": ["/dashboard"], "api_ids": [1, 2]}),
            ),
            patch(
                "app.services.auth_service.api_repository.list_permission_keys_by_ids",
                new=AsyncMock(return_value=["get/api/v1/user/list", "post/api/v1/role/create"]),
            ),
        ):
            permissions = await auth_service.get_current_user_api_permissions(user)

        self.assertEqual(permissions, ["get/api/v1/user/list", "post/api/v1/role/create"])

    async def test_get_current_user_info_hides_session_internal_fields(self) -> None:
        class DummyUserWithProfile(DummyUser):
            async def to_dict(self, **kwargs):
                exclude_fields = set(kwargs.get("exclude_fields") or [])
                payload = {
                    "id": self.id,
                    "username": self.username,
                    "session_version": self.session_version,
                    "refresh_token_jti": self.refresh_token_jti,
                    "email": "hidden@example.com",
                }
                return {key: value for key, value in payload.items() if key not in exclude_fields}

        user = DummyUserWithProfile(session_version=3, refresh_token_jti="hidden-jti")

        profile = await auth_service.get_current_user_info(user)

        self.assertNotIn("session_version", profile)
        self.assertNotIn("refresh_token_jti", profile)


class AuthControlSecurityTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_access_token_uses_fixed_audience_and_issuer(self) -> None:
        token = create_access_token(
            user_id=1,
            username="admin",
            is_superuser=True,
            session_version=1,
        )

        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"verify_signature": False, "verify_exp": False},
        )

        self.assertEqual(payload["aud"], JWT_TOKEN_AUDIENCE)
        self.assertEqual(payload["iss"], JWT_TOKEN_ISSUER)

    async def test_initialize_preserves_rate_limit_buckets(self) -> None:
        bucket_queryset = SimpleNamespace(delete=AsyncMock())

        with patch("app.core.dependency.RateLimitBucket.all", return_value=bucket_queryset):
            await AuthControl.initialize()

        bucket_queryset.delete.assert_not_awaited()

    async def test_dev_token_is_not_accepted(self) -> None:
        request = make_request()

        with self.assertRaisesRegex(AuthenticationError, "无效的Token"):
            await AuthControl.is_authed(request, "Bearer dev")

    async def test_access_token_requires_matching_session_version(self) -> None:
        request = make_request()
        user = DummyUser(session_version=2)
        access_token = create_access_token(
            user_id=user.id,
            username=user.username,
            is_superuser=user.is_superuser,
            session_version=1,
        )

        with patch("app.core.user_cache.user_repository.get", new=AsyncMock(return_value=user)):
            with self.assertRaisesRegex(AuthenticationError, "登录状态已失效"):
                await AuthControl.is_authed(request, f"Bearer {access_token}")

    async def test_permission_control_allows_api_granted_by_role(self) -> None:
        request = make_route_request(path="/api/v1/user/list")
        user = DummyUser(is_superuser=False)

        with (
            patch(
                "app.core.dependency.role_repository.list_permissions_for_user",
                new=AsyncMock(return_value={"menu_paths": ["/system/users"], "api_ids": [1]}),
            ),
            patch(
                "app.core.dependency.api_repository.list_permission_keys_by_ids",
                new=AsyncMock(return_value=["get/api/v1/user/list"]),
            ),
        ):
            await PermissionControl.has_permission(request, current_user=user)

    async def test_permission_control_rejects_missing_api_grant(self) -> None:
        request = make_route_request(path="/api/v1/user/list")
        user = DummyUser(is_superuser=False)

        with (
            patch(
                "app.core.dependency.role_repository.list_permissions_for_user",
                new=AsyncMock(return_value={"menu_paths": ["/dashboard"], "api_ids": []}),
            ),
            patch(
                "app.core.dependency.api_repository.list_permission_keys_by_ids",
                new=AsyncMock(return_value=[]),
            ),
        ):
            with self.assertRaisesRegex(AuthorizationError, "权限不足"):
                await PermissionControl.has_permission(request, current_user=user)

    def test_permission_control_resolves_full_path_for_nested_router(self) -> None:
        leaf_router = APIRouter()

        @leaf_router.get("/detail/{log_id}", summary="查看日志详情", tags=["审计日志"])
        async def detail(log_id: int, request: Request):
            user = DummyUser(is_superuser=False)
            await PermissionControl.has_permission(request, current_user=user)
            return {
                "log_id": log_id,
                "permission_code": PermissionControl.build_permission_code(request),
            }

        v1_router = APIRouter()
        v1_router.include_router(leaf_router, prefix="/auditlog")
        api_router = APIRouter()
        api_router.include_router(v1_router, prefix="/v1")

        app = FastAPI()
        app.include_router(api_router, prefix="/api")
        client = TestClient(app, raise_server_exceptions=False)

        with (
            patch(
                "app.core.dependency.role_repository.list_permissions_for_user",
                new=AsyncMock(return_value={"menu_paths": ["/auditlog"], "api_ids": [1]}),
            ),
            patch(
                "app.core.dependency.api_repository.list_permission_keys_by_ids",
                new=AsyncMock(return_value=["get/api/v1/auditlog/detail/{log_id}"]),
            ),
        ):
            allowed_response = client.get("/api/v1/auditlog/detail/42")

        self.assertEqual(allowed_response.status_code, 200)
        self.assertEqual(
            allowed_response.json(),
            {"log_id": 42, "permission_code": "get/api/v1/auditlog/detail/{log_id}"},
        )

        with (
            patch(
                "app.core.dependency.role_repository.list_permissions_for_user",
                new=AsyncMock(return_value={"menu_paths": ["/auditlog"], "api_ids": []}),
            ),
            patch(
                "app.core.dependency.api_repository.list_permission_keys_by_ids",
                new=AsyncMock(return_value=[]),
            ),
        ):
            denied_response = client.get("/api/v1/auditlog/detail/42")

        self.assertEqual(denied_response.status_code, 403)
        self.assertIn("路径:/api/v1/auditlog/detail/{log_id}", denied_response.json()["detail"])

    async def test_trusted_proxy_header_uses_original_client_ip(self) -> None:
        request = make_route_request(
            headers=[(b"x-forwarded-for", b"203.0.113.10, 10.0.0.1")],
            client=("10.0.0.1", 12345),
        )

        with (
            patch.object(AuthControl, "_trust_proxy_headers", True),
            patch.object(AuthControl, "_trusted_proxy_ips", {"10.0.0.1"}),
        ):
            self.assertEqual(AuthControl.get_client_ip(request), "203.0.113.10")

    async def test_untrusted_proxy_header_is_ignored(self) -> None:
        request = make_route_request(
            headers=[(b"x-forwarded-for", b"203.0.113.10, 10.0.0.2")],
            client=("198.51.100.7", 12345),
        )

        with (
            patch.object(AuthControl, "_trust_proxy_headers", True),
            patch.object(AuthControl, "_trusted_proxy_ips", {"10.0.0.1"}),
        ):
            self.assertEqual(AuthControl.get_client_ip(request), "198.51.100.7")


class AuditLogMiddlewareSecurityTestCase(unittest.TestCase):
    def test_sensitive_fields_are_redacted(self) -> None:
        middleware = HttpAuditLogMiddleware(app=None, methods=["POST"], exclude_paths=[])
        payload = {
            "old_password": "OldPass1!",
            "new_password": "NewPass1!",
            "access_token": "secret-access-token",
            "profile": {"refresh_token": "secret-refresh-token"},
        }

        self.assertEqual(
            middleware.redact_sensitive_data(payload),
            {
                "old_password": "***REDACTED***",
                "new_password": "***REDACTED***",
                "access_token": "***REDACTED***",
                "profile": {"refresh_token": "***REDACTED***"},
            },
        )

    def test_request_body_parser_extracts_password_fields_before_redaction(self) -> None:
        async def receive():
            return {
                "type": "http.request",
                "body": json.dumps({"old_password": "OldPass1!", "new_password": "NewPass1!"}).encode(),
                "more_body": False,
            }

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/base/update_password",
            "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345),
        }
        request = Request(scope, receive)
        middleware = HttpAuditLogMiddleware(app=None, methods=["POST"], exclude_paths=[])

        parsed_args = __import__("asyncio").run(middleware.get_request_args(request))
        redacted_args = middleware.redact_sensitive_data(parsed_args)

        self.assertEqual(redacted_args["old_password"], "***REDACTED***")
        self.assertEqual(redacted_args["new_password"], "***REDACTED***")

    def test_request_log_uses_declared_route_summary(self) -> None:
        app = FastAPI()

        @app.get("/healthz", summary="健康检查")
        async def healthz():
            return {"status": "ok"}

        request = make_route_request(path="/healthz")
        request.scope["app"] = app
        middleware = HttpAuditLogMiddleware(app=app, methods=["GET"], exclude_paths=[])

        data = __import__("asyncio").run(middleware.get_request_log(request, Response(status_code=200)))

        self.assertEqual(data["summary"], "健康检查")

    def test_request_log_rejects_missing_route_summary(self) -> None:
        app = FastAPI()

        @app.get("/missing-summary")
        async def missing_summary():
            return {"status": "ok"}

        request = make_route_request(path="/missing-summary")
        request.scope["app"] = app
        middleware = HttpAuditLogMiddleware(app=app, methods=["GET"], exclude_paths=[])

        with self.assertRaisesRegex(ValueError, "must declare summary"):
            __import__("asyncio").run(middleware.get_request_log(request, Response(status_code=200)))

    def test_request_log_resolves_nested_router_module_and_summary(self) -> None:
        leaf_router = APIRouter()

        @leaf_router.get("/list", summary="查看用户列表", tags=["用户管理"])
        async def list_users():
            return {"ok": True}

        v1_router = APIRouter()
        v1_router.include_router(leaf_router, prefix="/user")
        api_router = APIRouter()
        api_router.include_router(v1_router, prefix="/v1")

        app = FastAPI()
        app.add_middleware(HttpAuditLogMiddleware, methods=["GET"], exclude_paths=[])
        app.include_router(api_router, prefix="/api")

        # Direct call without FastAPI route dispatch still resolves nested routes via app.routes.
        request = make_route_request(path="/api/v1/user/list")
        request.scope["app"] = app
        middleware = HttpAuditLogMiddleware(app=app, methods=["GET"], exclude_paths=[])
        direct_data = __import__("asyncio").run(middleware.get_request_log(request, Response(status_code=200)))
        self.assertEqual(direct_data["module"], "用户管理")
        self.assertEqual(direct_data["summary"], "查看用户列表")

        # End-to-end middleware dispatch resolves nested route metadata from FastAPI's effective context.
        add_task_mock = AsyncMock()
        with patch("app.core.middlewares.BgTasks.add_task", new=add_task_mock):
            response = TestClient(app).get("/api/v1/user/list")

        self.assertEqual(response.status_code, 200)
        add_task_mock.assert_awaited_once()
        audit_kwargs = add_task_mock.await_args.kwargs
        self.assertEqual(audit_kwargs["module"], "用户管理")
        self.assertEqual(audit_kwargs["summary"], "查看用户列表")
        self.assertEqual(audit_kwargs["path"], "/api/v1/user/list")

    def test_streaming_response_bodies_are_skipped(self) -> None:
        class StreamingResponseStub:
            headers = {"content-type": "text/plain"}

        middleware = HttpAuditLogMiddleware(app=None, methods=["GET"], exclude_paths=[])

        data = __import__("asyncio").run(middleware.get_response_body(make_request(), StreamingResponseStub()))

        self.assertEqual(data, {"truncated": True, "message": "Streaming response skipped"})


if __name__ == "__main__":
    unittest.main()

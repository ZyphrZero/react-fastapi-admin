"""Comprehensive regression tests for all P0/P1/P2 architectural review fixes."""

from __future__ import annotations

import asyncio
import csv
import importlib
import io
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError as PydanticValidationError
from starlette.datastructures import UploadFile
from starlette.requests import Request
from tortoise import Tortoise
from tortoise.expressions import Q

from app.api.v1.base import base as base_api
from app.application import SPAStaticFiles, create_app
from app.cli import build_server_options
from app.controllers.upload import upload_controller
from app.core.bootstrap import bootstrap_database, refresh_api_metadata, seed_base_data, sync_default_role_permissions
from app.core.ctx import CTX_USER_ID, CTX_USER_NAME
from app.core.db_runtime import DatabaseRuntime
from app.core.dependency import AuthControl
from app.core.exceptions import AuthorizationError, RecordNotFoundError, ValidationError
from app.core.init_app import make_middlewares
from app.core.middlewares import HttpAuditLogMiddleware, IpWhitelistMiddleware
from app.core.overview import get_platform_overview
from app.models.admin import Api, AuditLog, Role, User
from app.repositories.audit_log_repository import AuditLogRepository
from app.schemas.audit_logs import AuditLogExportRequest
from app.schemas.roles import RoleUpdate
from app.schemas.system_settings import (
    ApplicationSettingsUpdate,
    LoggingSettingsUpdate,
    StorageProvider,
    StorageSettingsUpdate,
)
from app.schemas.users import UserUpdate
from app.services.audit_log_service import audit_log_service
from app.services.auth_service import auth_service
from app.services.role_admin_service import role_admin_service
from app.services.system_setting_service import system_setting_service
from app.services.user_admin_service import user_admin_service
from app.settings.config import Settings, settings
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario
from app.utils.jwt_utils import JWT_TOKEN_AUDIENCE, JWT_TOKEN_ISSUER, decode_token
from app.utils.log_control import AccessLogMiddleware
from app.utils.password import get_password_hash


class SecurityConfigAndJwtRegressionTestCase(unittest.TestCase):
    def test_cors_wildcard_with_credentials_is_rejected(self) -> None:
        with self.assertRaisesRegex(PydanticValidationError, "CORS_ALLOW_CREDENTIALS"):
            Settings(_env_file=None, CORS_ORIGINS=["*"], CORS_ALLOW_CREDENTIALS=True)

    def test_samesite_none_requires_secure_cookie(self) -> None:
        with self.assertRaisesRegex(PydanticValidationError, "REFRESH_TOKEN_COOKIE_SECURE"):
            Settings(
                _env_file=None,
                APP_ENV="dev",
                REFRESH_TOKEN_COOKIE_SAMESITE="none",
                REFRESH_TOKEN_COOKIE_SECURE=False,
            )

    def test_template_secret_key_placeholders_rejected_in_prod(self) -> None:
        for placeholder in (
            "replace_with_a_random_64_char_secret_key_before_startup",
            "replace_with_a_secure_random_64_char_secret_key",
            "change_me_to_something_very_long_1234567890",
        ):
            with self.assertRaisesRegex(PydanticValidationError, "SECRET_KEY"):
                Settings(_env_file=None, APP_ENV="prod", SECRET_KEY=placeholder)

    def test_jwt_algorithm_allowlist_and_required_exp_claim(self) -> None:
        with self.assertRaisesRegex(PydanticValidationError, "JWT_ALGORITHM"):
            Settings(_env_file=None, JWT_ALGORITHM="RS256")

        token_without_exp = jwt.encode(
            {
                "sub": "1",
                "user_id": 1,
                "token_type": "access",
                "session_version": 0,
                "iat": datetime.now(timezone.utc),
                "jti": "abc",
                "iss": JWT_TOKEN_ISSUER,
                "aud": JWT_TOKEN_AUDIENCE,
            },
            settings.SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        with self.assertRaises(jwt.MissingRequiredClaimError):
            decode_token(token_without_exp, expected_type="access")

    def test_db_connection_validated_and_no_stray_sqlite_on_postgres(self) -> None:
        with self.assertRaisesRegex(PydanticValidationError, "DB_CONNECTION"):
            Settings(_env_file=None, DB_CONNECTION="postgresql")

        pg_cfg = Settings(_env_file=None, DB_CONNECTION="postgres", DB_HOST="pg")
        self.assertEqual(list(pg_cfg.tortoise_orm["connections"].keys()), ["postgres"])

    def test_server_workers_configurable_and_sqlite_pinned_to_one(self) -> None:
        with patch("app.cli.platform.system", return_value="Linux"):
            with patch.object(settings, "DB_CONNECTION", "sqlite"):
                self.assertEqual(build_server_options()["workers"], 1)
            with (
                patch.object(settings, "DB_CONNECTION", "postgres"),
                patch.object(settings, "SERVER_RELOAD", False),
                patch.object(settings, "SERVER_WORKERS", 3),
            ):
                self.assertEqual(build_server_options()["workers"], 3)


class AuthCookieAndCsrfAsgiRegressionTestCase(unittest.TestCase):
    def test_asgi_login_and_logout_emit_set_cookie_headers_and_block_cross_origin_refresh(self) -> None:
        app = create_app()
        fake_user = SimpleNamespace(
            id=1,
            username="admin",
            is_active=True,
            is_superuser=True,
            session_version=0,
            refresh_token_jti="jti-1",
        )
        with (
            patch.object(
                base_api.auth_service,
                "login",
                new=AsyncMock(return_value={"access_token": "acc.jwt", "refresh_token": "ref.jwt", "username": "admin"}),
            ),
            patch.object(base_api.AuthControl, "enforce_rate_limit", new=AsyncMock()),
            patch.object(base_api.auth_service, "logout", new=AsyncMock()),
            patch("app.core.dependency.load_authed_user", new=AsyncMock(return_value=fake_user)),
            patch(
                "app.core.dependency.AuthControl._validate_access_token",
                return_value={"user_id": 1, "session_version": 0},
            ),
        ):
            with TestClient(app) as client:
                login_resp = client.post(
                    "/api/v1/base/access_token",
                    json={"username": "admin", "password": "Password1!"},
                )
                self.assertEqual(login_resp.status_code, 200)
                login_cookie = login_resp.headers.get("set-cookie", "")
                self.assertIn("refresh_token=ref.jwt", login_cookie)
                self.assertIn("HttpOnly", login_cookie)
                self.assertEqual(login_resp.headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(login_resp.headers.get("x-frame-options"), "DENY")

                # Cross-origin refresh request from untrusted origin must be rejected (CSRF defense).
                client.cookies.set("refresh_token", "ref.jwt")
                csrf_resp = client.post(
                    "/api/v1/base/refresh_token",
                    headers={"Origin": "https://evil.example"},
                )
                self.assertEqual(csrf_resp.status_code, 403)

                logout_resp = client.post(
                    "/api/v1/base/logout",
                    headers={"Authorization": "Bearer acc.jwt"},
                )
                self.assertEqual(logout_resp.status_code, 200)
                logout_cookie = logout_resp.headers.get("set-cookie", "")
                self.assertIn("refresh_token=", logout_cookie)
                self.assertIn("Max-Age=0", logout_cookie)
                self.assertIn("HttpOnly", logout_cookie)


class UploadAndSettingsSecurityRegressionTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_delete_local_file_blocks_path_traversal(self) -> None:
        storage_settings = {"provider": "local", "local_full_url": "", "local_upload_dir": "uploads"}
        for bad_path in (
            "/static/../.env",
            "/static/../../etc/passwd",
            "/static/uploads/..\\..\\.env",
            "/static/C:/Windows/win.ini",
        ):
            with self.assertRaises(Exception) as ctx:
                await upload_controller.delete_local_file(bad_path, storage_settings)
            self.assertEqual(getattr(ctx.exception, "status_code", None), 400)

    async def test_upload_rejects_xss_extensions_and_fake_images(self) -> None:
        for bad_name in ("evil.html", "xss.svg", "payload.js", "noext"):
            upload = UploadFile(file=io.BytesIO(b"<script>alert(1)</script>"), filename=bad_name)
            with self.assertRaises(Exception) as ctx:
                await upload_controller.check_file(upload)
            self.assertEqual(getattr(ctx.exception, "status_code", None), 400)

        fake_png = UploadFile(file=io.BytesIO(b"not a real png"), filename="fake.png")
        with self.assertRaises(Exception) as ctx:
            await upload_controller.check_image_file(fake_png)
        self.assertEqual(getattr(ctx.exception, "status_code", None), 400)

    def test_settings_schemas_block_path_traversal_and_unsafe_image_urls(self) -> None:
        with self.assertRaises(PydanticValidationError):
            StorageSettingsUpdate(local_upload_dir="../../etc")
        with self.assertRaises(PydanticValidationError):
            LoggingSettingsUpdate(logs_root="../outside")
        with self.assertRaises(PydanticValidationError):
            ApplicationSettingsUpdate(login_page_image_url='javascript:alert(1)')
        with self.assertRaises(PydanticValidationError):
            ApplicationSettingsUpdate(login_page_image_url='https://example.com/a.png")')

    async def test_storage_settings_masks_secret_and_preserves_existing_on_blank_update(self) -> None:
        stored: dict = {}

        async def fake_set_value(*, key: str, value: dict, description: str | None = None):
            stored.clear()
            stored.update(value)

        async def fake_get_value(key: str, default=None):
            return dict(stored) if stored else default

        with (
            patch("app.services.system_setting_service.system_setting_repository.set_value", new=AsyncMock(side_effect=fake_set_value)),
            patch("app.services.system_setting_service.system_setting_repository.get_value", new=AsyncMock(side_effect=fake_get_value)),
        ):
            first = await system_setting_service.update_storage_settings(
                StorageSettingsUpdate(
                    provider=StorageProvider.OSS,
                    oss_access_key_id="ak-1",
                    oss_access_key_secret="super-secret-value",
                    oss_bucket_name="bucket-a",
                    oss_endpoint="oss-cn-hangzhou.aliyuncs.com",
                )
            )
            self.assertEqual(first["oss_access_key_secret"], "")
            self.assertTrue(first["oss_access_key_secret_configured"])

            # Runtime settings still receive the real stored secret for backend uploads.
            runtime_cfg = await system_setting_service.get_runtime_storage_settings()
            self.assertEqual(runtime_cfg["oss_access_key_secret"], "super-secret-value")

            # Subsequent update leaving secret blank preserves the stored secret.
            second = await system_setting_service.update_storage_settings(
                StorageSettingsUpdate(
                    provider=StorageProvider.OSS,
                    oss_access_key_id="ak-2",
                    oss_access_key_secret="",
                    oss_bucket_name="bucket-a",
                    oss_endpoint="oss-cn-hangzhou.aliyuncs.com",
                )
            )
            self.assertTrue(second["oss_access_key_secret_configured"])
            self.assertEqual(stored["oss_access_key_secret"], "super-secret-value")


class MigrationsCursorAndDataLayerRegressionTestCase(unittest.TestCase):
    def test_all_migrations_generate_valid_postgres_and_mysql_ddl(self) -> None:
        m0 = importlib.import_module("migrations.models.0_20261208031918_init")
        m1 = importlib.import_module("migrations.models.1_20261208153028_upgrade_api_and_audit_log")
        m2 = importlib.import_module("migrations.models.2_20261208162300_add_user_uuid")
        m3 = importlib.import_module("migrations.models.3_20261208175500_add_api_unique_and_audit_indexes")

        pg_db = SimpleNamespace(
            capabilities=SimpleNamespace(dialect="postgres"),
            execute_query_dict=AsyncMock(return_value=[{"id": 1}]),
        )
        mysql_db = SimpleNamespace(
            capabilities=SimpleNamespace(dialect="mysql"),
            execute_query_dict=AsyncMock(return_value=[{"id": 1}]),
        )

        pg_sql = "\n".join(asyncio.run(m.upgrade(pg_db)) for m in (m0, m1, m2, m3))
        self.assertNotIn("AUTOINCREMENT", pg_sql)
        self.assertIn("SERIAL NOT NULL PRIMARY KEY", pg_sql)
        self.assertIn("BOOL NOT NULL DEFAULT FALSE", pg_sql)
        self.assertIn('ALTER COLUMN "uuid" SET NOT NULL', pg_sql)

        mysql_sql = "\n".join(asyncio.run(m.upgrade(mysql_db)) for m in (m0, m1, m2, m3))
        self.assertNotIn("AUTOINCREMENT", mysql_sql)
        self.assertNotIn("CREATE INDEX IF NOT EXISTS", mysql_sql)
        self.assertNotIn("CREATE UNIQUE INDEX IF NOT EXISTS", mysql_sql)
        self.assertIn("AUTO_INCREMENT", mysql_sql)
        self.assertIn("MODIFY COLUMN `uuid` VARCHAR(36) NOT NULL", mysql_sql)

    def test_fresh_sqlite_bootstrap_and_cursor_pagination_no_dropped_rows(self) -> None:
        async def scenario():
            with tempfile.TemporaryDirectory() as tmpdir:
                db_file = str(Path(tmpdir) / "fresh.sqlite3")
                with patch.object(settings, "DB_CONNECTION", "sqlite"), patch.object(settings, "DB_FILE", db_file):
                    await bootstrap_database()
                    rt = DatabaseRuntime()
                    await rt.initialize()
                    try:
                        async with rt.activate():
                            await seed_base_data()
                            await refresh_api_metadata()
                            await sync_default_role_permissions()

                            for i in range(1, 5):
                                await AuditLog.create(user_id=1, username="admin", path=f"/p/{i}")

                            repo = AuditLogRepository()
                            seen_ids: list[int] = []
                            cursor = None
                            for _ in range(10):
                                page = await repo.list_logs(page_size=1, cursor=cursor, base_q=Q(is_deleted=False))
                                seen_ids.extend(row["id"] for row in page["data"])
                                cursor = page["next_cursor"]
                                if not cursor:
                                    break
                            self.assertEqual(seen_ids, [4, 3, 2, 1])

                            # Mixed aware/naive start_time/end_time must not raise TypeError.
                            mixed = await audit_log_service.list_audit_logs(
                                start_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                                end_time=datetime(2030, 1, 1),
                            )
                            self.assertEqual(mixed["total"], 4)
                    finally:
                        await rt.close()

        asyncio.run(scenario())

    def test_rbac_user_protections_overview_scoping_and_atomic_refresh(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            admin_role = await Role.create(name="管理员", desc="内置", menu_paths=["/dashboard"], api_ids=[])
            normal_role = await Role.create(name="普通用户", desc="内置", menu_paths=["/dashboard"], api_ids=[])
            api1 = await Api.create(path="/api/v1/user/list", method="GET", summary="用户列表", tags="用户")
            api2 = await Api.create(path="/api/v1/role/list", method="GET", summary="角色列表", tags="角色")
            api3 = await Api.create(path="/api/v1/api/list", method="GET", summary="接口列表", tags="接口")
            r_sub1 = await Role.create(name="子角色1", desc="", menu_paths=["/dashboard"], api_ids=[api1.id])
            r_sub2 = await Role.create(name="子角色2", desc="", menu_paths=["/dashboard"], api_ids=[api2.id])
            r_mgr = await Role.create(
                name="子管理员",
                desc="",
                menu_paths=["/dashboard", "/system/users", "/system/roles"],
                api_ids=[api1.id, api2.id, api3.id],
            )

            su = await User.create(
                username="root_su",
                password=get_password_hash("Admin@123456"),
                is_active=True,
                is_superuser=True,
            )
            await su.roles.add(admin_role)

            mgr = await User.create(
                username="sub_mgr",
                password=get_password_hash("User@123456"),
                is_active=True,
                is_superuser=False,
            )
            await mgr.roles.add(r_mgr)

            target = await User.create(
                username="normal_u",
                password=get_password_hash("User@123456"),
                is_active=True,
                is_superuser=False,
            )
            await target.roles.add(r_sub1, r_sub2)

            # 1. Non-existent target user raises 404 RecordNotFoundError (NOT 401 AuthenticationError!).
            with self.assertRaises(RecordNotFoundError):
                await user_admin_service.get_user_detail(999999)
            with self.assertRaises(RecordNotFoundError):
                await user_admin_service.delete_user(user_id=999999, actor=su)

            # 2. UserUpdate with empty password is rejected instead of wiping password to NULL.
            with self.assertRaisesRegex(ValidationError, "重置密码"):
                await user_admin_service.update_user(UserUpdate(id=target.id, password=""), actor=su)
            refreshed_target = await User.get(id=target.id)
            self.assertIsNotNone(refreshed_target.password)

            # 3. Last active superuser cannot be demoted even if an inactive superuser exists.
            await User.create(
                username="inactive_su",
                password=get_password_hash("Admin@123456"),
                is_active=False,
                is_superuser=True,
            )
            with self.assertRaisesRegex(ValidationError, "最后一个活跃的超级管理员"):
                await user_admin_service.update_user(UserUpdate(id=su.id, is_superuser=False), actor=su)

            # 4. Disabling user atomically bumps session_version and clears refresh_token_jti.
            target.refresh_token_jti = "old-jti"
            await target.save(update_fields=["refresh_token_jti"])
            await user_admin_service.update_user(UserUpdate(id=target.id, is_active=False), actor=su)
            disabled_target = await User.get(id=target.id)
            self.assertEqual(disabled_target.session_version, 1)
            self.assertIsNone(disabled_target.refresh_token_jti)

            # 5. Built-in roles cannot be deleted or modified by non-superuser; in-use custom role cannot be deleted.
            with self.assertRaisesRegex(ValidationError, "内置系统角色禁止删除"):
                await role_admin_service.delete_role(normal_role.id, actor=su)
            with self.assertRaisesRegex(AuthorizationError, "内置系统角色"):
                await role_admin_service.update_role(RoleUpdate(id=normal_role.id, api_ids=[api1.id]), actor=mgr)
            with self.assertRaisesRegex(ValidationError, "已分配给"):
                await role_admin_service.delete_role(r_sub1.id, actor=su)

            # 6. Multi-role aggregation peer escalation blocked on update_role.
            with self.assertRaisesRegex(AuthorizationError, "聚合权限"):
                await role_admin_service.update_role(
                    RoleUpdate(
                        id=r_sub2.id,
                        menu_paths=["/dashboard", "/system/users", "/system/roles"],
                        api_ids=[api2.id, api3.id],
                    ),
                    actor=mgr,
                )

            # 7. /base/overview scopes normal user to own activity only.
            await AuditLog.create(user_id=su.id, username="root_su", module="系统设置", path="/api/v1/system_settings/storage", status=200)
            await AuditLog.create(user_id=target.id, username="normal_u", module="个人中心", path="/api/v1/base/userinfo", status=200)
            scoped = await get_platform_overview(target)
            self.assertEqual(scoped["scope"], "self")
            self.assertNotIn("database", scoped["system"])
            self.assertEqual([item["username"] for item in scoped["recent_activities"]], ["normal_u"])

            # 8. Atomic single-use refresh token rotation rejects reuse.
            pair = await auth_service.build_token_pair(su)
            first_refresh = await auth_service.refresh_access_token(pair["refresh_token"])
            self.assertIn("access_token", first_refresh)
            with self.assertRaisesRegex(Exception, "刷新令牌已失效"):
                await auth_service.refresh_access_token(pair["refresh_token"])

            # 9. Prefetched m2m to_dict reuses cache without issuing extra DB queries.
            prefetched_users = await User.filter(id=su.id).prefetch_related("roles")
            conn = Tortoise.get_connection("sqlite")
            with patch.object(conn, "execute_query_dict", side_effect=AssertionError("Unexpected N+1 query!")):
                serialized = await prefetched_users[0].to_dict(m2m=True)
            self.assertEqual([r["name"] for r in serialized["roles"]], ["管理员"])

        run_db_scenario(scenario())


class MiddlewareSpaAndProxyRegressionTestCase(unittest.TestCase):
    def test_xff_right_to_left_defeats_leftmost_spoofing(self) -> None:
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/base/userinfo",
            "query_string": b"",
            "headers": [(b"x-forwarded-for", b"127.0.0.1, 203.0.113.99, 10.0.0.1")],
            "client": ("10.0.0.1", 12345),
        }
        req = Request(scope, receive)
        with (
            patch.object(AuthControl, "_trust_proxy_headers", True),
            patch.object(AuthControl, "_trusted_proxy_ips", {"10.0.0.1"}),
        ):
            self.assertEqual(AuthControl.get_client_ip(req), "203.0.113.99")

    def test_global_ip_whitelist_middleware_blocks_public_auth_and_allows_health(self) -> None:
        app = FastAPI()
        app.add_middleware(IpWhitelistMiddleware, exempt_paths=["/health"])

        @app.get("/health")
        async def health():
            return {"status": "ok"}

        @app.post("/api/v1/base/access_token")
        async def login():
            return {"ok": True}

        with patch.object(AuthControl, "_ip_whitelist", {"192.168.1.100"}):
            client = TestClient(app)
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.post("/api/v1/base/access_token").status_code, 403)

    def test_spa_static_files_returns_404_for_unknown_api_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = Path(tmpdir)
            (dist / "index.html").write_text("<!doctype html><html>SPA</html>", encoding="utf-8")
            (dist / "assets").mkdir()
            (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
            app = FastAPI()
            app.mount("/", SPAStaticFiles(directory=dist, html=True), name="frontend")
            client = TestClient(app)

            root_resp = client.get("/")
            self.assertEqual(root_resp.status_code, 200)
            self.assertEqual(root_resp.headers.get("cache-control"), "no-cache")
            dashboard_resp = client.get("/dashboard")
            self.assertEqual(dashboard_resp.status_code, 200)
            self.assertEqual(dashboard_resp.headers.get("cache-control"), "no-cache")
            asset_resp = client.get("/assets/app.js")
            self.assertEqual(asset_resp.status_code, 200)
            self.assertEqual(asset_resp.headers.get("cache-control"), "public, max-age=31536000, immutable")
            self.assertEqual(client.get("/api/v1/nonexistent").status_code, 404)
            self.assertEqual(client.post("/api/v1/nonexistent").status_code, 404)

    def test_pure_asgi_audit_propagates_ctx_user_redacts_raw_body_and_logs_destructive_audit_ops(self) -> None:
        audit_mw = [m for m in make_middlewares() if m.cls is HttpAuditLogMiddleware][0]
        self.assertNotIn("/api/v1/auditlog/clear", audit_mw.kwargs["exclude_paths"])
        self.assertNotIn("/api/v1/auditlog/delete", audit_mw.kwargs["exclude_paths"])

        observed_outer_user: list[tuple[int, str]] = []

        class OuterProbeMiddleware:
            def __init__(self, app):
                self.app = app

            async def __call__(self, scope, receive, send):
                await self.app(scope, receive, send)
                if scope["type"] == "http":
                    observed_outer_user.append((CTX_USER_ID.get(), CTX_USER_NAME.get()))

        app = FastAPI()
        app.add_middleware(HttpAuditLogMiddleware, methods=["POST"], exclude_paths=["/health"])
        app.add_middleware(OuterProbeMiddleware)

        @app.post("/api/v1/base/access_token", summary="登录", tags=["基础模块"])
        async def login_stub():
            CTX_USER_ID.set(42)
            CTX_USER_NAME.set("alice")
            return {"ok": True}

        add_task_mock = AsyncMock()
        with patch("app.core.middlewares.BgTasks.add_task", new=add_task_mock):
            resp = TestClient(app).post(
                "/api/v1/base/access_token",
                content=b"{malformed-password=TopSecret123!",
                headers={"content-type": "application/json"},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(observed_outer_user, [(42, "alice")])
        captured = add_task_mock.await_args.kwargs
        self.assertEqual(captured["request_body"], {"raw_body": "***REDACTED***"})

    def test_csv_export_neutralizes_formula_injection(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            await AuditLog.create(
                user_id=0,
                username="=CMD|' /C calc'!A0",
                path="/api/v1/base/access_token",
                error_msg="+SUM(A1:A2)",
                status=422,
            )
            with tempfile.TemporaryDirectory() as tmpdir:
                with patch("app.services.audit_log_service.AUDIT_EXPORT_DIR", Path(tmpdir)):
                    res = await audit_log_service.export_audit_logs(AuditLogExportRequest())
                    csv_path = audit_log_service.resolve_export_file_path(res["filename"])
                    with csv_path.open("r", encoding="utf-8-sig") as handle:
                        rows = list(csv.DictReader(handle))
                    self.assertEqual(rows[0]["用户名"], "'=CMD|' /C calc'!A0")
                    self.assertEqual(rows[0]["异常诊断摘要"], "'+SUM(A1:A2)")

        run_db_scenario(scenario())

    def test_access_log_middleware_respects_dynamic_toggle_and_anchored_skips(self) -> None:
        mw = AccessLogMiddleware(app=None, skip_paths=["/health", "/docs"])
        self.assertTrue(mw.should_skip_logging("/health"))
        self.assertTrue(mw.should_skip_logging("/health/deps"))
        self.assertFalse(mw.should_skip_logging("/api/v1/users/docs"))


if __name__ == "__main__":
    unittest.main()

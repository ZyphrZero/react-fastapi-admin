"""Comprehensive regression suite covering PY-SEC-01 through PY-SEC-20 hardening."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError as PydanticValidationError
from starlette.datastructures import UploadFile
from starlette.requests import Request

from app.api.v1.base import base as base_api
from app.application import SafeStaticFiles, SPAStaticFiles, create_app
from app.controllers.upload import MAX_GIF_FRAMES, upload_controller
from app.core.dependency import AuthControl
from app.core.exceptions import AuthorizationError, RateLimitError, ValidationError
from app.core.middlewares import (
    API_CONTENT_SECURITY_POLICY,
    SPA_CONTENT_SECURITY_POLICY,
    ApiIpPreRateLimitMiddleware,
    HttpAuditLogMiddleware,
    RequestBodyLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.overview import get_platform_overview
from app.core.user_cache import invalidate_user_cache, invalidate_users_cache
from app.models.admin import Api, AuditLog, Role, User
from app.schemas.audit_logs import AuditLogExportRequest
from app.schemas.login import CredentialsSchema
from app.schemas.roles import RoleCreate
from app.schemas.system_settings import (
    ApplicationSettingsUpdate,
    LoggingSettingsUpdate,
    StorageProvider,
    StorageSettingsUpdate,
)
from app.schemas.users import ProfileUpdate, ResetPasswordRequest, UserUpdate
from app.services.audit_log_service import _sanitize_csv_cell, audit_log_service
from app.services.auth_service import auth_service
from app.services.role_admin_service import role_admin_service
from app.services.upload_service import upload_service
from app.services.user_admin_service import user_admin_service
from app.settings.config import Settings, settings
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario
from app.utils.jwt_utils import JWT_TOKEN_AUDIENCE, JWT_TOKEN_ISSUER, decode_token
from app.utils.log_control import _strip_log_control_chars
from app.utils.minio_utils import (
    MAX_SYNC_GET_OBJECT_BYTES,
    AsyncMinioStorage,
    MinioClient,
    StorageBucket,
    StorageError,
    StorageUnavailableError,
)
from app.utils.password import (
    get_password_hash,
    get_password_strength_score,
    validate_bcrypt_password_length,
    verify_password,
)
from app.utils.redis_utils import MAX_REDIS_DESERIALIZE_BYTES, CustomRedisClient, _loads_cache_value


def _make_request(
    *,
    client_host: str = "127.0.0.1",
    headers: list[tuple[bytes, bytes]] | None = None,
    scheme: str = "http",
    path: str = "/api/v1/base/refresh_token",
) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "scheme": scheme,
        "path": path,
        "query_string": b"",
        "headers": headers or [],
        "client": (client_host, 12345),
    }
    return Request(scope)


def _make_png_bytes(width: int = 8, height: int = 8) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(12, 120, 210)).save(buf, format="PNG")
    return buf.getvalue()


def _make_animated_gif_bytes(frames: int) -> bytes:
    buf = io.BytesIO()
    images = [Image.new("RGB", (4, 4), (i % 255, (i * 7) % 255, (i * 13) % 255)) for i in range(frames)]
    images[0].save(buf, format="GIF", save_all=True, append_images=images[1:], duration=10, loop=0)
    return buf.getvalue()


class TestProxyIpAndRateLimitHardening(unittest.IsolatedAsyncioTestCase):
    def test_multi_header_xff_stops_on_malformed_hop_and_ignores_untrusted_proxy(self) -> None:
        with (
            patch.object(AuthControl, "_trust_proxy_headers", True),
            patch.object(AuthControl, "_trusted_proxy_ips", ["127.0.0.1", "10.0.0.0/8"]),
        ):
            # Wire-order merge of two XFF headers from trusted proxy.
            req_valid = _make_request(
                client_host="10.0.0.5",
                headers=[
                    (b"x-forwarded-for", b"203.0.113.10"),
                    (b"x-forwarded-for", b"10.0.0.2"),
                ],
            )
            self.assertEqual(AuthControl.get_client_ip(req_valid), "203.0.113.10")

            # Malformed rightmost hop must stop immediately and return direct_ip (not forged leftmost or X-Real-IP).
            req_poisoned = _make_request(
                client_host="10.0.0.5",
                headers=[
                    (b"x-forwarded-for", b"198.51.100.7, not-an-ip"),
                    (b"x-real-ip", b"198.51.100.8"),
                ],
            )
            self.assertEqual(AuthControl.get_client_ip(req_poisoned), "10.0.0.5")

            # Direct untrusted client cannot spoof XFF or X-Real-IP.
            req_untrusted = _make_request(
                client_host="198.51.100.99",
                headers=[
                    (b"x-forwarded-for", b"127.0.0.1"),
                    (b"x-real-ip", b"127.0.0.1"),
                ],
            )
            self.assertEqual(AuthControl.get_client_ip(req_untrusted), "198.51.100.99")

    async def test_auth_rate_limit_enforced_even_when_global_rate_limit_disabled(self) -> None:
        AuthControl._fallback_rate_limit_store.clear()
        with (
            patch.object(settings, "RATE_LIMIT_ENABLED", False),
            patch.object(settings, "REDIS_ENABLED", False),
        ):
            await AuthControl.enforce_auth_rate_limit("login:test-bucket", max_requests=2, window_seconds=60)
            await AuthControl.enforce_auth_rate_limit("login:test-bucket", max_requests=2, window_seconds=60)
            with self.assertRaises(RateLimitError):
                await AuthControl.enforce_auth_rate_limit("login:test-bucket", max_requests=2, window_seconds=60)

    def test_pre_audit_ip_rate_limit_blocks_burst_with_429(self) -> None:
        AuthControl._fallback_rate_limit_store.clear()
        app = FastAPI()
        app.add_middleware(ApiIpPreRateLimitMiddleware)

        @app.get("/api/v1/ping")
        async def _ping():
            return {"ok": True}

        with (
            patch.object(settings, "RATE_LIMIT_ENABLED", True),
            patch.object(settings, "REDIS_ENABLED", False),
            patch.object(settings, "RATE_LIMIT_MAX_REQUESTS", 1),
            patch.object(settings, "RATE_LIMIT_WINDOW_SECONDS", 60),
        ):
            with TestClient(app) as client:
                # Multiplier is 2x for unauth pre-limit (1 * 2 = 2 requests allowed, 3rd rejected).
                self.assertEqual(client.get("/api/v1/ping").status_code, 200)
                self.assertEqual(client.get("/api/v1/ping").status_code, 200)
                resp = client.get("/api/v1/ping")
                self.assertEqual(resp.status_code, 429)

    async def test_login_account_rate_limit_blocks_distributed_ip_brute_force(self) -> None:
        AuthControl._fallback_rate_limit_store.clear()
        seen_keys: list[str] = []

        async def _record_key(key: str, *, max_requests: int | None = None, window_seconds: int | None = None):
            seen_keys.append(key)

        req1 = _make_request(client_host="203.0.113.1")
        req2 = _make_request(client_host="203.0.113.2")
        with (
            patch.object(AuthControl, "enforce_auth_rate_limit", side_effect=_record_key),
            patch.object(
                base_api.auth_service,
                "login",
                new=AsyncMock(return_value={"access_token": "a", "refresh_token": "r", "username": "Alice"}),
            ),
        ):
            await base_api.login_access_token(CredentialsSchema(username="Alice", password="Password1!"), req1)
            await base_api.login_access_token(CredentialsSchema(username="  alice ", password="Password1!"), req2)

        acct_keys = [k for k in seen_keys if k.startswith("login_acct:")]
        self.assertEqual(len(acct_keys), 2)
        self.assertEqual(acct_keys[0], acct_keys[1])
        self.assertNotIn("alice", acct_keys[0].lower())


class TestRefreshCsrfAndJwtHardening(unittest.TestCase):
    def test_refresh_csrf_requires_xhr_header_origin_and_blocks_downgrade_or_spoof(self) -> None:
        # Missing X-Requested-With rejected.
        req_no_xhr = _make_request(
            headers=[(b"host", b"admin.example.com"), (b"origin", b"http://admin.example.com")]
        )
        with self.assertRaises(AuthorizationError):
            base_api.verify_refresh_request_origin(req_no_xhr)

        # Sec-Fetch-Site: cross-site rejected even with XHR header.
        req_cross_site = _make_request(
            headers=[
                (b"host", b"admin.example.com"),
                (b"origin", b"http://admin.example.com"),
                (b"x-requested-with", b"XMLHttpRequest"),
                (b"sec-fetch-site", b"cross-site"),
            ]
        )
        with self.assertRaises(AuthorizationError):
            base_api.verify_refresh_request_origin(req_cross_site)

        # Missing both Origin and Referer rejected.
        req_no_origin = _make_request(
            headers=[(b"host", b"admin.example.com"), (b"x-requested-with", b"XMLHttpRequest")]
        )
        with self.assertRaises(AuthorizationError):
            base_api.verify_refresh_request_origin(req_no_origin)

        # Untrusted direct client cannot spoof X-Forwarded-Host.
        with patch.object(AuthControl, "_trust_proxy_headers", False):
            req_spoof_host = _make_request(
                client_host="203.0.113.5",
                headers=[
                    (b"host", b"admin.example.com"),
                    (b"x-forwarded-host", b"evil.example.com"),
                    (b"origin", b"http://evil.example.com"),
                    (b"x-requested-with", b"XMLHttpRequest"),
                ],
            )
            with self.assertRaises(AuthorizationError):
                base_api.verify_refresh_request_origin(req_spoof_host)

        # HTTPS downgrade rejected.
        req_downgrade = _make_request(
            scheme="https",
            headers=[
                (b"host", b"admin.example.com"),
                (b"origin", b"http://admin.example.com"),
                (b"x-requested-with", b"XMLHttpRequest"),
            ],
        )
        with self.assertRaises(AuthorizationError):
            base_api.verify_refresh_request_origin(req_downgrade)

        # Valid same-origin request with X-Requested-With passes.
        req_ok = _make_request(
            scheme="https",
            headers=[
                (b"host", b"admin.example.com"),
                (b"origin", b"https://admin.example.com"),
                (b"x-requested-with", b"XMLHttpRequest"),
                (b"sec-fetch-site", b"same-origin"),
            ],
        )
        base_api.verify_refresh_request_origin(req_ok)

    def test_jwt_strict_claim_type_and_consistency_validation(self) -> None:
        base_claims = {
            "sub": "1",
            "user_id": 1,
            "token_type": "access",
            "session_version": 0,
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc).timestamp() + 300,
            "jti": "valid-jti",
            "iss": JWT_TOKEN_ISSUER,
            "aud": JWT_TOKEN_AUDIENCE,
        }
        invalid_mutations = [
            {"user_id": True},  # bool is a subclass of int in Python
            {"user_id": 0},
            {"session_version": False},
            {"session_version": -1},
            {"sub": "2"},  # sub != str(user_id)
            {"jti": "   "},
        ]
        for mutation in invalid_mutations:
            claims = {**base_claims, **mutation}
            token = jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
            with self.assertRaises(jwt.InvalidTokenError):
                decode_token(token, expected_type="access")


class TestPasswordAndSessionHardening(unittest.IsolatedAsyncioTestCase):
    def test_password_long_input_short_circuit(self) -> None:
        huge = "Aa1!" * 2000  # 8000 bytes
        ok, msg = validate_bcrypt_password_length(huge)
        self.assertFalse(ok)
        self.assertIn("72", msg)

        valid_hash = get_password_hash("StrongPass1!")
        self.assertFalse(verify_password(huge, valid_hash))
        score_info = get_password_strength_score(huge)
        self.assertEqual(score_info["score"], 0)

    def test_role_change_invalidates_user_sessions_and_role_update_invalidates_user_caches(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            admin = await User.create(
                username="rootadmin",
                email="rootadmin@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=True,
            )
            role_a = await Role.create(name="编辑员", desc="A", menu_paths=["/dashboard"], api_ids=[])
            role_b = await Role.create(name="审核员", desc="B", menu_paths=["/dashboard"], api_ids=[])
            normal = await User.create(
                username="member1",
                email="member1@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=False,
                session_version=1,
                refresh_token_jti="active-jti",
            )
            await normal.roles.add(role_a)

            await user_admin_service.update_user(UserUpdate(id=normal.id, role_ids=[role_b.id]), actor=admin)
            refreshed = await User.get(id=normal.id)
            self.assertEqual(refreshed.session_version, 2)
            self.assertIsNone(refreshed.refresh_token_jti)

            with patch("app.services.role_admin_service.invalidate_users_cache", new=AsyncMock()) as inv_mock:
                from app.schemas.roles import RoleUpdate

                await role_admin_service.update_role(
                    RoleUpdate(id=role_b.id, menu_paths=["/dashboard", "/system/users"]),
                    actor=admin,
                )
            inv_mock.assert_awaited_once_with([normal.id])

        run_db_scenario(scenario())

    async def test_user_cache_invalidation_retries_once_under_shield(self) -> None:
        delete_mock = AsyncMock(side_effect=[RuntimeError("transient"), 1])
        fake_client = SimpleNamespace(delete=delete_mock)
        with (
            patch.object(settings, "REDIS_ENABLED", True),
            patch("app.core.user_cache.get_common_redis_client", return_value=fake_client),
        ):
            await invalidate_user_cache(42)
            await invalidate_users_cache([42, 42])
        self.assertGreaterEqual(delete_mock.await_count, 2)

    def test_concurrent_superuser_demotion_cannot_leave_zero_active_superusers(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            su1 = await User.create(
                username="su1",
                email="su1@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=True,
            )
            su2 = await User.create(
                username="su2",
                email="su2@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=True,
            )
            results = await asyncio.gather(
                user_admin_service.update_user(UserUpdate(id=su1.id, is_superuser=False), actor=su2),
                user_admin_service.update_user(UserUpdate(id=su2.id, is_superuser=False), actor=su1),
                return_exceptions=True,
            )
            errors = [r for r in results if isinstance(r, ValidationError)]
            self.assertEqual(len(errors), 1)
            remaining = await User.filter(is_superuser=True, is_active=True).count()
            self.assertEqual(remaining, 1)

        run_db_scenario(scenario())

    async def test_reset_password_rejects_self_and_any_superuser(self) -> None:
        su1 = SimpleNamespace(id=1, is_superuser=True, is_active=True, password=get_password_hash("OldPass1!"))
        su2 = SimpleNamespace(id=2, is_superuser=True, is_active=True, password=get_password_hash("OldPass1!"))
        with patch("app.services.user_admin_service.user_repository.get", new=AsyncMock(return_value=su1)):
            with self.assertRaises(ValidationError):
                await user_admin_service.reset_user_password(
                    ResetPasswordRequest(user_id=1, new_password="NewPass1!"), actor=su1
                )
            with self.assertRaises(ValidationError):
                await user_admin_service.reset_user_password(
                    ResetPasswordRequest(user_id=1, new_password="NewPass1!"), actor=su2
                )


class TestHttpLimitsCspLoggingAndConfigHardening(unittest.TestCase):
    def test_request_body_limit_rejects_oversized_auth_and_json_payloads_with_413(self) -> None:
        app = FastAPI()
        app.add_middleware(RequestBodyLimitMiddleware)

        @app.post("/api/v1/base/access_token")
        async def _login(payload: dict):
            return payload

        @app.post("/api/v1/items")
        async def _items(payload: dict):
            return payload

        with TestClient(app) as client:
            # Auth endpoint cap is 64 KiB.
            oversized_auth = json.dumps({"username": "a", "password": "x" * (70 * 1024)})
            resp_auth = client.post(
                "/api/v1/base/access_token",
                content=oversized_auth,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(resp_auth.status_code, 413)

            # Standard JSON endpoint cap is 1 MiB.
            oversized_json = json.dumps({"data": "x" * (1100 * 1024)})
            resp_json = client.post(
                "/api/v1/items",
                content=oversized_json,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(resp_json.status_code, 413)

    def test_tiered_csp_headers_and_safe_static_files_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            static_root = Path(tmpdir) / "storage"
            (static_root / "uploads" / "document").mkdir(parents=True)
            (static_root / "uploads" / "avatar").mkdir(parents=True)
            (static_root / "uploads" / "document" / "report.txt").write_text("hello", encoding="utf-8")
            (static_root / "uploads" / "avatar" / "me.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
            (static_root / "app.log").write_text("secret log", encoding="utf-8")

            spa_root = Path(tmpdir) / "dist"
            spa_root.mkdir(parents=True)
            (spa_root / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

            app = FastAPI()
            app.add_middleware(SecurityHeadersMiddleware)
            app.mount("/static", SafeStaticFiles(directory=str(static_root)), name="static")
            app.mount("/", SPAStaticFiles(directory=str(spa_root), html=True), name="spa")

            @app.get("/api/v1/ping")
            async def _ping():
                return {"ok": True}

            with TestClient(app) as client:
                api_resp = client.get("/api/v1/ping")
                self.assertEqual(api_resp.headers.get("content-security-policy"), API_CONTENT_SECURITY_POLICY)

                # .log files must be blocked with 404.
                self.assertEqual(client.get("/static/app.log").status_code, 404)

                # Non-avatar/image document must force attachment download.
                doc_resp = client.get("/static/uploads/document/report.txt")
                self.assertEqual(doc_resp.status_code, 200)
                self.assertEqual(doc_resp.headers.get("content-disposition"), "attachment")

                # Avatar stays inline.
                avatar_resp = client.get("/static/uploads/avatar/me.webp")
                self.assertEqual(avatar_resp.status_code, 200)
                self.assertIsNone(avatar_resp.headers.get("content-disposition"))

                # SPA index.html receives SPA CSP.
                spa_resp = client.get("/")
                self.assertEqual(spa_resp.status_code, 200)
                self.assertEqual(spa_resp.headers.get("content-security-policy"), SPA_CONTENT_SECURITY_POLICY)

    def test_log_control_char_stripping(self) -> None:
        self.assertEqual(_strip_log_control_chars("GET /a\r\nFAKE LOG\x00"), "GET /aFAKE LOG")

    def test_settings_and_schema_validation_hardening(self) -> None:
        # Log root cannot overlap storage root.
        with self.assertRaises(PydanticValidationError):
            LoggingSettingsUpdate(logs_root="storage/logs")

        # SSRF OSS endpoints blocked; RFC1918 private MinIO host allowed.
        for bad_ep in (
            "127.0.0.1:9000",
            "localhost:9000",
            "169.254.169.254",
            "100.100.100.200",
            "metadata.google.internal",
        ):
            with self.assertRaises(PydanticValidationError):
                StorageSettingsUpdate(provider=StorageProvider.OSS, oss_endpoint=bad_ep)

        ok_minio = StorageSettingsUpdate(
            provider=StorageProvider.OSS,
            oss_access_key_id="ak",
            oss_access_key_secret="sk",
            oss_bucket_name="bucket",
            oss_endpoint="10.0.0.8:9000",
        )
        self.assertEqual(ok_minio.oss_endpoint, "10.0.0.8:9000")
        ok_oss = StorageSettingsUpdate(
            provider=StorageProvider.OSS,
            oss_access_key_id="ak",
            oss_access_key_secret="sk",
            oss_bucket_name="bucket",
            oss_endpoint="oss-cn-hangzhou.aliyuncs.com",
        )
        self.assertEqual(ok_oss.oss_endpoint, "oss-cn-hangzhou.aliyuncs.com")

        # Protocol-relative URLs blocked.
        with self.assertRaises(PydanticValidationError):
            ApplicationSettingsUpdate(login_page_image_url="//evil.example/bg.png")
        with self.assertRaises(PydanticValidationError):
            ProfileUpdate(avatar="//evil.example/avatar.png")

        # Bounds on PASSWORD_MIN_LENGTH & TMP_RETAIN_HOURS & URL escaping in get_database_url.
        with self.assertRaises(PydanticValidationError):
            Settings(_env_file=None, PASSWORD_MIN_LENGTH=73)
        with self.assertRaises(PydanticValidationError):
            Settings(_env_file=None, TMP_RETAIN_HOURS=0)

        pg_cfg = Settings(
            _env_file=None,
            DB_CONNECTION="postgres",
            DB_HOST="pg.internal",
            DB_USERNAME="admin@corp",
            DB_PASSWORD="p@ss/w:rd#1",
            DB_SSLMODE="require",
            REDIS_SSL=True,
        )
        self.assertIn("admin%40corp:p%40ss%2Fw%3Ard%231@pg.internal", pg_cfg.get_database_url())
        self.assertEqual(pg_cfg.tortoise_orm["connections"]["postgres"]["credentials"]["ssl"], "require")
        self.assertTrue(pg_cfg.common_redis_config["ssl"])

        # Role array bounds.
        with self.assertRaises(PydanticValidationError):
            RoleCreate(name="oversized", menu_paths=[f"/m{i}" for i in range(101)])

    def test_health_deps_uses_ttl_cache(self) -> None:
        app = create_app()
        fake_check = AsyncMock(return_value={"db": "ok", "redis": "skip", "minio": "skip"})
        with patch("app.application.health_service.collect_deps_health", new=fake_check):
            with TestClient(app) as client:
                r1 = client.get("/health/deps")
                r2 = client.get("/health/deps")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(fake_check.await_count, 1)

    def test_unauthenticated_404_probe_omits_payload_in_audit_log(self) -> None:
        recorded: list[dict] = []

        async def _capture_task(func, *args, **kwargs):
            recorded.append(kwargs)

        app = FastAPI()
        app.add_middleware(HttpAuditLogMiddleware, methods=["POST", "GET"], exclude_paths=[])

        with patch("app.core.middlewares.BgTasks.add_task", new=AsyncMock(side_effect=_capture_task)):
            with TestClient(app) as client:
                resp = client.post(
                    "/api/v1/nonexistent_probe?foo=bar",
                    json={"probe": "payload"},
                )
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(len(recorded), 1)
        self.assertIsNone(recorded[0]["query_params"])
        self.assertIsNone(recorded[0]["request_body"])
        self.assertIsNone(recorded[0]["response_body"])


class TestUploadAndAvatarSecurityHardening(unittest.IsolatedAsyncioTestCase):
    async def test_polyglot_image_animated_gif_and_canonical_extension_renaming(self) -> None:
        png_bytes = _make_png_bytes()

        # Polyglot PNG + <script> rejected.
        polyglot = UploadFile(file=io.BytesIO(png_bytes + b"<script>alert(1)</script>"), filename="evil.png")
        with self.assertRaises(HTTPException) as ctx:
            await upload_controller.check_image_file(polyglot)
        self.assertEqual(ctx.exception.status_code, 400)

        # Excessive animated GIF frames rejected.
        big_gif = _make_animated_gif_bytes(MAX_GIF_FRAMES + 2)
        gif_upload = UploadFile(file=io.BytesIO(big_gif), filename="bomb.gif")
        with self.assertRaises(HTTPException) as ctx:
            await upload_controller.check_image_file(gif_upload)
        self.assertEqual(ctx.exception.status_code, 400)

        # PNG bytes with .jpg extension saved as canonical .png.
        with tempfile.TemporaryDirectory() as tmpdir:
            storage_root = Path(tmpdir) / "storage"
            storage_root.mkdir(parents=True)
            fake_settings = {"provider": "local", "local_full_url": "", "local_upload_dir": "uploads"}
            disguised = UploadFile(file=io.BytesIO(png_bytes), filename="photo.jpg")
            with (
                patch.object(settings, "BASE_DIR", Path(tmpdir)),
                patch.object(upload_controller, "get_storage_settings", new=AsyncMock(return_value=fake_settings)),
            ):
                res = await upload_controller.upload_image(disguised)
            self.assertTrue(res["url"].endswith(".png"))

    async def test_local_delete_containment_in_use_guard_and_superuser_rbac(self) -> None:
        normal_user = SimpleNamespace(id=2, is_superuser=False)
        with self.assertRaises(HTTPException) as ctx_list:
            await upload_service.list_files(actor=normal_user)
        self.assertEqual(ctx_list.exception.status_code, 403)
        with self.assertRaises(HTTPException) as ctx_del:
            await upload_service.delete_file("/static/uploads/image/a.png", actor=normal_user)
        self.assertEqual(ctx_del.exception.status_code, 403)

        storage_cfg = {"provider": "local", "local_full_url": "https://cdn.example.com", "local_upload_dir": "uploads"}
        # Boundary check prevents https://cdn.example.com.evil.com match.
        self.assertFalse(upload_controller.is_local_file_key("https://cdn.example.com.evil.com/a.png", storage_cfg))
        self.assertTrue(upload_controller.is_local_file_key("https://cdn.example.com/uploads/a.png", storage_cfg))

        # OSS URL builder never emits https://https://.
        oss_url = upload_controller.build_oss_file_url(
            {"oss_bucket_domain": "https://cdn.example.com/", "oss_bucket_name": "b", "oss_endpoint": "oss.example.com"},
            "uploads/image/a.png",
        )
        self.assertEqual(oss_url, "https://cdn.example.com/uploads/image/a.png")

        with tempfile.TemporaryDirectory() as tmpdir:
            storage_root = Path(tmpdir) / "storage"
            (storage_root / "uploads").mkdir(parents=True)
            (storage_root / "outside.txt").write_text("keep", encoding="utf-8")
            with patch.object(settings, "BASE_DIR", Path(tmpdir)):
                # Cannot delete files outside local_upload_dir even inside storage_root.
                with self.assertRaises(HTTPException) as ctx_out:
                    await upload_controller.delete_local_file("/static/outside.txt", storage_cfg)
                self.assertEqual(ctx_out.exception.status_code, 400)
                self.assertTrue((storage_root / "outside.txt").exists())

                # Cannot delete active login_page_image_url (409).
                with (
                    patch.object(upload_controller, "get_storage_settings", new=AsyncMock(return_value=storage_cfg)),
                    patch.object(settings, "_login_page_image_url", "/static/uploads/image/login.png"),
                ):
                    with self.assertRaises(HTTPException) as ctx_409:
                        await upload_controller.delete_file("/static/uploads/image/login.png")
                    self.assertEqual(ctx_409.exception.status_code, 409)

    async def test_set_public_acl_scopes_to_avatar_and_image_only(self) -> None:
        seen_prefixes: list[str] = []

        class _FakeBucket:
            def put_object_acl(self, key, acl):
                pass

        fake_oss2 = SimpleNamespace(
            OBJECT_ACL_PUBLIC_READ="public-read",
            ObjectIterator=lambda bucket, prefix: (seen_prefixes.append(prefix) or []),
        )
        oss_cfg = {
            "provider": "oss",
            "oss_upload_dir": "uploads",
            "oss_access_key_id": "ak",
            "oss_access_key_secret": "sk",
            "oss_bucket_name": "bucket",
            "oss_endpoint": "oss-cn-hangzhou.aliyuncs.com",
        }
        with (
            patch("app.controllers.upload.OSS_AVAILABLE", True),
            patch("app.controllers.upload.oss2", fake_oss2),
            patch.object(upload_controller, "get_storage_settings", new=AsyncMock(return_value=oss_cfg)),
            patch.object(upload_controller, "build_oss_bucket", return_value=_FakeBucket()),
        ):
            res = await upload_controller.set_public_acl(None)
            self.assertTrue(res["success"])
            self.assertEqual(seen_prefixes, ["uploads/avatar/", "uploads/image/"])

            with self.assertRaises(HTTPException) as ctx:
                await upload_controller.set_public_acl("document/")
            self.assertEqual(ctx.exception.status_code, 400)

    def test_profile_avatar_requires_managed_avatar_url_and_cleans_unreferenced_old_avatar(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            with tempfile.TemporaryDirectory() as tmpdir:
                storage_root = Path(tmpdir) / "storage"
                avatar_dir = storage_root / "uploads" / "avatar" / "20260101"
                avatar_dir.mkdir(parents=True)
                old_file = avatar_dir / "old.webp"
                new_file = avatar_dir / "new.webp"
                old_file.write_bytes(b"old")
                new_file.write_bytes(b"new")

                user = await User.create(
                    username="avatar_user",
                    email="avatar_user@example.com",
                    password=get_password_hash("StrongPass1!"),
                    avatar="/static/uploads/avatar/20260101/old.webp",
                    is_active=True,
                    is_superuser=False,
                )
                local_cfg = {"provider": "local", "local_full_url": "", "local_upload_dir": "uploads"}
                with (
                    patch.object(settings, "BASE_DIR", Path(tmpdir)),
                    patch.object(upload_controller, "get_storage_settings", new=AsyncMock(return_value=local_cfg)),
                ):
                    # External or wrong-category URL rejected.
                    with self.assertRaises(ValidationError):
                        await auth_service.update_current_user_profile(
                            user, ProfileUpdate(avatar="https://evil.example/a.png")
                        )
                    with self.assertRaises(ValidationError):
                        await auth_service.update_current_user_profile(
                            user, ProfileUpdate(avatar="/static/uploads/document/a.pdf")
                        )
                    # Valid managed avatar accepted and unreferenced old avatar deleted.
                    await auth_service.update_current_user_profile(
                        user, ProfileUpdate(avatar="/static/uploads/avatar/20260101/new.webp")
                    )
                    self.assertFalse(old_file.exists())
                    self.assertTrue(new_file.exists())

        run_db_scenario(scenario())


class TestAuditLogAndOverviewIsolationHardening(unittest.TestCase):
    def test_csv_formula_sanitization_blocks_extended_prefixes_and_leading_whitespace(self) -> None:
        for payload in ("=1+1", "+cmd", "-2+3", "@SUM(1,2)", "|calc", "%20=1", "\t=1", "  =CMD|a", "\n+1"):
            sanitized = _sanitize_csv_cell(payload)
            self.assertTrue(sanitized.startswith("'"), f"Expected leading quote for {payload!r}, got {sanitized!r}")
        self.assertEqual(_sanitize_csv_cell("normal text"), "normal text")

    def test_non_superuser_audit_log_and_overview_isolation_plus_owned_export_download(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            su = await User.create(
                username="superroot",
                email="superroot@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=True,
            )
            auditor = await User.create(
                username="auditor1",
                email="auditor1@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=False,
            )
            other_auditor = await User.create(
                username="auditor2",
                email="auditor2@example.com",
                password=get_password_hash("StrongPass1!"),
                is_active=True,
                is_superuser=False,
            )
            audit_list_api = await Api.create(
                path="/api/v1/auditlog/list",
                method="GET",
                summary="查看操作日志",
                tags="审计日志",
            )
            auditor_role = await Role.create(
                name="审计员",
                desc="审计只读",
                menu_paths=["/audit-log"],
                api_ids=[audit_list_api.id],
            )
            await auditor.roles.add(auditor_role)

            su_log = await AuditLog.create(
                request_id="req-su-1",
                user_id=su.id,
                username=su.username,
                module="用户管理",
                summary="超管操作",
                method="POST",
                path="/api/v1/user/update",
                status=200,
                response_code=200,
                response_time=10,
                ip_address="127.0.0.1",
            )
            sys_log = await AuditLog.create(
                request_id="req-sys-2",
                user_id=auditor.id,
                username=auditor.username,
                module="系统设置",
                summary="修改存储配置",
                method="POST",
                path="/api/v1/system_settings/storage",
                status=200,
                response_code=200,
                response_time=12,
                ip_address="127.0.0.1",
            )
            normal_log = await AuditLog.create(
                request_id="req-norm-3",
                user_id=auditor.id,
                username=auditor.username,
                module="用户管理",
                summary="查看用户列表",
                method="GET",
                path="/api/v1/user/list",
                status=200,
                response_code=200,
                response_time=15,
                ip_address="127.0.0.1",
            )

            # Non-superuser sees only normal_log; superuser sees all 3.
            auditor_list = await audit_log_service.list_audit_logs(actor=auditor)
            self.assertEqual([row["id"] for row in auditor_list["data"]], [normal_log.id])
            self.assertEqual(auditor_list["total"], 1)

            su_list = await audit_log_service.list_audit_logs(actor=su)
            self.assertEqual(su_list["total"], 3)

            # Detail endpoint blocks superuser & system_settings logs for non-superuser.
            with self.assertRaises(AuthorizationError):
                await audit_log_service.get_audit_log_detail(su_log.id, actor=auditor)
            with self.assertRaises(AuthorizationError):
                await audit_log_service.get_audit_log_detail(sys_log.id, actor=auditor)
            ok_detail = await audit_log_service.get_audit_log_detail(normal_log.id, actor=auditor)
            self.assertEqual([item["id"] for item in ok_detail["recent_actor_logs"]], [normal_log.id])

            # Statistics & Overview also isolate restricted logs for non-superuser.
            auditor_stats = await audit_log_service.get_audit_log_statistics(days=7, actor=auditor)
            self.assertEqual(auditor_stats["summary"]["total"], 1)
            overview = await get_platform_overview(current_user=auditor)
            self.assertEqual(overview["scope"], "global")
            self.assertEqual([item["id"] for item in overview["recent_activities"]], [normal_log.id])

            # Streaming CSV export uses owner-tagged 64-bit random filename & enforces owner check on download.
            with tempfile.TemporaryDirectory() as tmpdir:
                with patch("app.services.audit_log_service.AUDIT_EXPORT_DIR", Path(tmpdir)):
                    export_res = await audit_log_service.export_audit_logs(AuditLogExportRequest(), actor=auditor)
                    self.assertEqual(export_res["count"], 1)
                    self.assertRegex(
                        export_res["filename"],
                        rf"^auditlog_export_u{auditor.id}_\d{{14}}_[0-9a-f]{{16}}\.csv$",
                    )
                    # Owner can download.
                    owner_path = audit_log_service.resolve_export_file_path(export_res["filename"], actor=auditor)
                    with owner_path.open("r", encoding="utf-8-sig") as handle:
                        rows = list(csv.DictReader(handle))
                    self.assertEqual(len(rows), 1)
                    # Another non-superuser is denied (403).
                    with self.assertRaises(AuthorizationError):
                        audit_log_service.resolve_export_file_path(export_res["filename"], actor=other_auditor)
                    # Superuser can still download.
                    self.assertEqual(
                        audit_log_service.resolve_export_file_path(export_res["filename"], actor=su), owner_path
                    )

        run_db_scenario(scenario())


class TestStorageRedisTaskiqHardening(unittest.TestCase):
    def test_minio_sanitizes_unavailable_errors_and_sync_guards(self) -> None:
        mock_client = MagicMock()
        mock_client._client.stat_object.side_effect = ConnectionError("secret-internal-host:9000 refused")
        storage = AsyncMinioStorage(client=mock_client)

        with self.assertRaises(StorageUnavailableError) as ctx:
            asyncio.run(storage.stat_object(StorageBucket.DEFAULT, "valid/key.bin"))
        self.assertNotIn("secret-internal-host", ctx.exception.detail)

        # Synchronous MinioClient validates object key and caps get_object bytes.
        sync_wrapper = object.__new__(MinioClient)
        sync_wrapper.bucket_name = "app"
        fake_resp = MagicMock()
        fake_resp.read.return_value = b"x" * (MAX_SYNC_GET_OBJECT_BYTES + 1)
        sync_wrapper._client = MagicMock()
        sync_wrapper._client.get_object.return_value = fake_resp

        with self.assertRaises(StorageError):
            sync_wrapper.get_object("../escape.bin")
        with self.assertRaises(StorageError) as oversize_ctx:
            sync_wrapper.get_object("valid/huge.bin")
        self.assertEqual(oversize_ctx.exception.error_code, "STORAGE_OBJECT_TOO_LARGE")

    def test_redis_ssl_passthrough_get_raw_and_deserialize_size_cap(self) -> None:
        captured_kwargs: dict = {}
        fake_raw = SimpleNamespace(
            ping=AsyncMock(),
            aclose=AsyncMock(),
            get=AsyncMock(return_value="12345"),
        )
        fake_module = SimpleNamespace(
            Redis=lambda **kwargs: (captured_kwargs.update(kwargs) or fake_raw)
        )
        client = CustomRedisClient({"host": "redis.internal", "port": 6380, "ssl": True, "prefix": "rbac:"})
        with patch("app.utils.redis_utils._import_aioredis", return_value=fake_module):
            asyncio.run(client.connect())
            raw_val = asyncio.run(client.get_raw("numeric-token"))
        self.assertTrue(captured_kwargs.get("ssl"))
        self.assertEqual(raw_val, "12345")

        oversized = "{" + ("a" * MAX_REDIS_DESERIALIZE_BYTES) + "}"
        self.assertIsNone(_loads_cache_value(oversized))

    def test_taskiq_broker_and_deploy_hardening_invariants(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        broker_src = (repo_root / "app" / "taskiq" / "broker.py").read_text(encoding="utf-8")
        self.assertIn("JSONSerializer", broker_src)
        self.assertIn("serializer=JSONSerializer()", broker_src)
        self.assertIn('"rediss" if settings.REDIS_SSL else "redis"', broker_src)
        self.assertIn('settings.BASE_DIR / ".runtime"', broker_src)
        self.assertNotIn("tempfile.gettempdir()", broker_src)

        gitignore_lines = {
            line.strip() for line in (repo_root / ".gitignore").read_text(encoding="utf-8").splitlines()
        }
        self.assertNotIn(".dockerignore", gitignore_lines)
        self.assertIn("/.runtime/", gitignore_lines)

        dockerignore_text = (repo_root / ".dockerignore").read_text(encoding="utf-8")
        for expected in ("deploy/", ".runtime/", ".env.development", "db.sqlite3-wal"):
            self.assertIn(expected, dockerignore_text)

        dockerfile_text = (repo_root / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("10001", dockerfile_text)

        install_sh = (repo_root / "deploy" / "install.sh").read_text(encoding="utf-8")
        self.assertIn("|| true", install_sh)
        self.assertIn("chmod 600", install_sh)


if __name__ == "__main__":
    unittest.main()

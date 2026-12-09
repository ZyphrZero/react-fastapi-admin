import csv
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import APIRouter, Depends, FastAPI
from fastapi.responses import JSONResponse, Response
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.api.v1.auditlog.auditlog import router as auditlog_router
from app.api.v1.base.base import attach_audit_user_from_token_payload
from app.core.dependency import AuthControl
from app.core.exceptions import AuthorizationError, InvalidParameterError, RecordNotFoundError
from app.core.middlewares import HttpAuditLogMiddleware, RequestIdMiddleware
from app.models.admin import Api, AuditLog, Role, User
from app.repositories.api_repository import ApiRepository, ApiRouteDefinition
from app.schemas.apis import ApiBatchTagsUpdate, ApiTagRename, ApiUpdate
from app.schemas.audit_logs import AuditLogExportRequest
from app.services.api_admin_service import api_admin_service
from app.services.audit_log_service import audit_log_service, parse_user_agent
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario
from app.utils.jwt_utils import create_access_token


def _make_request(
    *,
    method: str = "POST",
    path: str = "/api/v1/base/access_token",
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
    }
    return Request(scope, receive)


class ApiCatalogAndMultiModuleGovernanceTestCase(unittest.TestCase):
    def test_multi_method_routes_expand_to_individual_definitions(self) -> None:
        async def dummy_dep():
            return None

        router = APIRouter()

        @router.api_route(
            "/item",
            methods=["GET", "POST"],
            summary="读写条目",
            tags=["条目模块"],
            dependencies=[Depends(dummy_dep)],
        )
        async def handle_item():
            return {"ok": True}

        definitions = ApiRepository.build_route_definitions(router.routes, path_prefix="/api/v1")
        self.assertEqual(
            [(item.method, item.path, item.tags) for item in definitions],
            [
                ("GET", "/api/v1/item", "条目模块"),
                ("POST", "/api/v1/item", "条目模块"),
            ],
        )

    def test_persistent_customization_batch_module_ops_and_role_cleanup(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            initial_routes = [
                ApiRouteDefinition(method="GET", path="/api/v1/user/list", summary="查看用户列表", tags="用户管理"),
                ApiRouteDefinition(method="POST", path="/api/v1/user/update", summary="更新用户", tags="用户管理"),
                ApiRouteDefinition(method="DELETE", path="/api/v1/legacy/remove", summary="旧接口", tags="历史模块"),
            ]

            first_sync = await api_admin_service.refresh_api_catalog(initial_routes)
            self.assertEqual(first_sync["created"], 3)
            self.assertEqual(first_sync["updated"], 0)
            self.assertEqual(first_sync["removed"], 0)

            all_apis = await Api.all().order_by("path")
            by_path = {item.path: item for item in all_apis}
            role = await Role.create(
                name="运维角色",
                desc="测试角色",
                menu_paths=["/dashboard"],
                api_ids=[item.id for item in all_apis],
            )

            # Update summary & tags; verify path/method remain immutable and is_customized persists.
            user_list_api = by_path["/api/v1/user/list"]
            updated = await api_admin_service.update_api(
                ApiUpdate(
                    id=user_list_api.id,
                    path="/api/v1/tampered/path",
                    method="DELETE",
                    summary="分页查询系统用户",
                    tags="账号中心",
                )
            )
            self.assertEqual(updated["path"], "/api/v1/user/list")
            self.assertEqual(updated["method"], "GET")
            self.assertEqual(updated["summary"], "分页查询系统用户")
            self.assertEqual(updated["tags"], "账号中心")
            self.assertTrue(updated["is_customized"])
            self.assertEqual(updated["role_count"], 1)

            # Default sync (overwrite_custom=False) preserves customized APIs while updating non-customized code changes!
            next_routes = [
                ApiRouteDefinition(method="GET", path="/api/v1/user/list", summary="查看用户列表", tags="用户管理"),
                ApiRouteDefinition(method="POST", path="/api/v1/user/update", summary="修改用户资料", tags="用户管理"),
                ApiRouteDefinition(method="POST", path="/api/v1/role/create", summary="创建角色", tags="角色管理"),
            ]
            smart_sync = await api_admin_service.refresh_api_catalog(next_routes, overwrite_custom=False)
            self.assertEqual(smart_sync["created"], 1)
            self.assertEqual(smart_sync["removed"], 1)
            self.assertEqual(smart_sync["updated"], 1)  # /user/update summary changed in code and wasn't customized
            self.assertEqual(smart_sync["preserved_custom"], 1)  # /user/list kept custom metadata
            self.assertEqual(smart_sync["cleaned_roles"], 1)

            preserved_api = await Api.get(id=user_list_api.id)
            self.assertEqual(preserved_api.summary, "分页查询系统用户")
            self.assertEqual(preserved_api.tags, "账号中心")
            self.assertTrue(preserved_api.is_customized)

            code_updated_api = await Api.get(id=by_path["/api/v1/user/update"].id)
            self.assertEqual(code_updated_api.summary, "修改用户资料")
            self.assertFalse(code_updated_api.is_customized)

            refreshed_role = await Role.get(id=role.id)
            self.assertNotIn(by_path["/api/v1/legacy/remove"].id, refreshed_role.api_ids)

            # Batch move multiple APIs into a newly created module & rename that module.
            role_create_api = await Api.get(path="/api/v1/role/create")
            batch_res = await api_admin_service.batch_update_tags(
                ApiBatchTagsUpdate(
                    api_ids=[user_list_api.id, role_create_api.id],
                    tags="权限与身份治理",
                )
            )
            self.assertEqual(batch_res["total"], 2)

            rename_res = await api_admin_service.rename_tag(
                ApiTagRename(old_tag="权限与身份治理", new_tag="IAM安全中心")
            )
            self.assertEqual(rename_res["updated"], 2)
            self.assertEqual((await Api.get(id=role_create_api.id)).tags, "IAM安全中心")

            # List APIs with live catalog comparison & filters.
            with patch(
                "app.services.api_admin_service.build_api_catalog_route_definitions",
                return_value=next_routes,
            ):
                customized_page = await api_admin_service.list_apis(
                    page=1,
                    page_size=20,
                    status="customized",
                )
                self.assertEqual(customized_page["total"], 2)
                self.assertEqual(customized_page["summary"]["customized_count"], 2)
                self.assertEqual(customized_page["summary"]["method_counts"], {"GET": 1, "POST": 2})

                iam_page = await api_admin_service.list_apis(page=1, page_size=20, tags="IAM安全中心")
                self.assertEqual(iam_page["total"], 2)

            # Forced reset (overwrite_custom=True) restores all customized records back to code defaults.
            forced_sync = await api_admin_service.refresh_api_catalog(next_routes, overwrite_custom=True)
            self.assertEqual(forced_sync["updated"], 2)
            self.assertEqual(forced_sync["preserved_custom"], 0)
            reset_api = await Api.get(id=user_list_api.id)
            self.assertEqual(reset_api.summary, "查看用户列表")
            self.assertEqual(reset_api.tags, "用户管理")
            self.assertFalse(reset_api.is_customized)

            # Deleting an API also cleans role.api_ids.
            await api_admin_service.delete_api(user_list_api.id)
            final_role = await Role.get(id=role.id)
            self.assertNotIn(user_list_api.id, final_role.api_ids)

        run_db_scenario(scenario())


class AuditLogMiddlewareStructuredCaptureTestCase(unittest.TestCase):
    def test_redaction_covers_storage_and_api_secrets_without_redacting_policy_flags(self) -> None:
        middleware = HttpAuditLogMiddleware(app=None, methods=["POST"], exclude_paths=[])
        payload = {
            "oss_access_key_secret": "my-oss-secret",
            "confirmPassword": "Confirm1!",
            "api_key": "sk-live-secret",
            "password_min_length": 8,
            "password_require_uppercase": True,
            "token_type": "bearer",
        }
        redacted = middleware.redact_sensitive_data(payload)
        self.assertEqual(redacted["oss_access_key_secret"], "***REDACTED***")
        self.assertEqual(redacted["confirmPassword"], "***REDACTED***")
        self.assertEqual(redacted["api_key"], "***REDACTED***")
        self.assertEqual(redacted["password_min_length"], 8)
        self.assertTrue(redacted["password_require_uppercase"])
        self.assertEqual(redacted["token_type"], "bearer")

    def test_separated_query_body_headers_request_id_and_error_outcome_capture(self) -> None:
        app = FastAPI()
        app.add_middleware(HttpAuditLogMiddleware, methods=["GET", "POST"], exclude_paths=[])
        app.add_middleware(RequestIdMiddleware)

        router = APIRouter()

        @router.post("/orders/{order_id}", summary="更新订单状态", tags=["订单中心"])
        async def update_order(order_id: int):
            return JSONResponse(
                status_code=422,
                content={"code": 422, "msg": f"订单 {order_id} 状态不可逆转", "data": None},
            )

        app.include_router(router, prefix="/api/v1")

        add_task_mock = AsyncMock()
        with patch("app.core.middlewares.BgTasks.add_task", new=add_task_mock):
            response = TestClient(app).post(
                "/api/v1/orders/88?dry_run=true&tag=a&tag=b",
                json={"status": "cancelled", "secret_key": "top-secret"},
                headers={
                    "Authorization": "Bearer super-secret-jwt",
                    "Cookie": "refresh_token=secret-cookie",
                    "X-Request-Id": "req-order-88",
                    "User-Agent": "curl/8.7.1",
                },
            )

        self.assertEqual(response.status_code, 422)
        add_task_mock.assert_awaited_once()
        captured = add_task_mock.await_args.kwargs

        self.assertEqual(captured["request_id"], "req-order-88")
        self.assertEqual(captured["path"], "/api/v1/orders/88")
        self.assertEqual(captured["route_path"], "/api/v1/orders/{order_id}")
        self.assertEqual(captured["module"], "订单中心")
        self.assertEqual(captured["query_params"], {"dry_run": "true", "tag": ["a", "b"]})
        self.assertEqual(captured["request_body"], {"status": "cancelled", "secret_key": "***REDACTED***"})
        self.assertEqual(captured["request_headers"]["authorization"], "Bearer ***REDACTED***")
        self.assertEqual(captured["request_headers"]["cookie"], "***REDACTED***")
        self.assertEqual(captured["response_code"], 422)
        self.assertEqual(captured["error_msg"], "订单 88 状态不可逆转")
        self.assertEqual(captured["log_level"], "warning")

    def test_trusted_proxy_ip_auth_attribution_and_user_agent_parser(self) -> None:
        app = FastAPI()

        @app.post("/api/v1/base/access_token", summary="获取token", tags=["基础模块"])
        async def login_stub():
            return {"ok": True}

        long_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36 " + (
            "X" * 550
        )
        request = _make_request(
            method="POST",
            path="/api/v1/base/access_token",
            headers=[
                (b"x-forwarded-for", b"198.51.100.88, 10.0.0.1"),
                (b"user-agent", long_ua.encode("latin-1")),
            ],
            client=("10.0.0.1", 54321),
        )
        request.scope["app"] = app

        token = create_access_token(user_id=9, username="ops_admin", is_superuser=False, session_version=1)
        attach_audit_user_from_token_payload(request, {"access_token": token, "username": "ops_admin"})

        middleware = HttpAuditLogMiddleware(app=app, methods=["POST"], exclude_paths=[])
        with (
            patch.object(AuthControl, "_trust_proxy_headers", True),
            patch.object(AuthControl, "_trusted_proxy_ips", {"10.0.0.1"}),
        ):
            data = __import__("asyncio").run(middleware.get_request_log(request, Response(status_code=200)))

        self.assertEqual(data["ip_address"], "198.51.100.88")
        self.assertEqual(data["user_id"], 9)
        self.assertEqual(data["username"], "ops_admin")
        self.assertEqual(data["operation_type"], "登录")
        self.assertEqual(len(data["user_agent"]), 512)

        parsed_browser = parse_user_agent(data["user_agent"])
        self.assertEqual(parsed_browser["browser"], "Chrome 131")
        self.assertEqual(parsed_browser["os"], "Windows 10 / 11")
        self.assertEqual(parsed_browser["device"], "桌面端")

        parsed_cli = parse_user_agent("curl/8.6.0")
        self.assertEqual(parsed_cli["browser"], "cURL 8.6.0")
        self.assertEqual(parsed_cli["client_type"], "cli")


class AuditLogDetailWorkbenchAndServiceTestCase(unittest.TestCase):
    def test_detail_enrichment_multi_module_filter_export_and_cleanup(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            now = datetime.now()

            recent_ok = await AuditLog.create(
                request_id="req-user-list-01",
                user_id=1,
                username="admin",
                module="用户管理",
                summary="查看用户列表",
                method="GET",
                path="/api/v1/user/list",
                route_path="/api/v1/user/list",
                status=200,
                response_code=200,
                response_time=28,
                query_params={"page": "1", "page_size": "20"},
                request_headers={"accept": "application/json", "authorization": "Bearer ***REDACTED***"},
                response_body={"code": 200, "msg": "成功", "data": []},
                response_headers={"content-type": "application/json"},
                ip_address="127.0.0.1",
                user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Edg/131.0.0.0",
                operation_type="查询",
                log_level="info",
            )
            recent_warn = await AuditLog.create(
                request_id="req-role-del-02",
                user_id=1,
                username="admin",
                module="角色管理",
                summary="删除角色",
                method="DELETE",
                path="/api/v1/role/delete",
                route_path="/api/v1/role/delete",
                status=403,
                response_code=403,
                response_time=620,
                query_params={"role_id": "2"},
                response_body={"code": 403, "msg": "内置管理员角色禁止删除"},
                error_msg="内置管理员角色禁止删除",
                ip_address="10.0.0.8",
                user_agent="curl/8.4.0",
                operation_type="删除",
                log_level="warning",
            )
            old_err = await AuditLog.create(
                request_id="req-upload-03",
                user_id=2,
                username="alice",
                module="文件上传",
                summary="上传图片",
                method="POST",
                path="/api/v1/upload/image",
                route_path="/api/v1/upload/image",
                status=500,
                response_code=500,
                response_time=1200,
                request_body={"file": {"filename": "banner.png", "size": 20480}},
                error_msg="存储桶连接超时",
                ip_address="127.0.0.1",
                operation_type="上传",
                log_level="error",
            )
            await AuditLog.filter(id=old_err.id).update(created_at=now - timedelta(days=10))

            # Page 1 + aggregate summary + dynamic available_modules.
            first_page = await audit_log_service.list_audit_logs(page_size=2)
            self.assertEqual(first_page["total"], 3)
            self.assertTrue(first_page["has_more"])
            self.assertEqual(first_page["summary"]["abnormal_count"], 2)
            self.assertEqual(first_page["summary"]["slow_count"], 2)
            module_names = [m["value"] for m in first_page["available_modules"]]
            self.assertCountEqual(module_names, ["用户管理", "角色管理", "文件上传"])

            # Multi-module exact filter & request_id filter.
            multi_mod = await audit_log_service.list_audit_logs(modules="角色管理,文件上传")
            self.assertEqual(multi_mod["total"], 2)

            by_req_id = await audit_log_service.list_audit_logs(request_id="req-role-del-02")
            self.assertEqual(by_req_id["total"], 1)
            self.assertEqual(by_req_id["data"][0]["id"], recent_warn.id)

            # Enriched Detail Workbench payload.
            detail = await audit_log_service.get_audit_log_detail(recent_warn.id)
            self.assertEqual(detail["request_id"], "req-role-del-02")
            self.assertEqual(detail["query_params"], {"role_id": "2"})
            self.assertEqual(detail["client_info"]["browser"], "cURL 8.4.0")
            self.assertEqual(detail["diagnosis"]["category"], "权限不足或访问受限 (403)")
            self.assertEqual(detail["diagnosis"]["message"], "内置管理员角色禁止删除")
            self.assertEqual(detail["payload_meta"]["query_param_count"], 1)
            # Operator timeline includes both `recent_ok` and `recent_warn` for user_id=1.
            self.assertEqual(len(detail["recent_actor_logs"]), 2)
            self.assertTrue(
                any(item["is_current"] and item["id"] == recent_warn.id for item in detail["recent_actor_logs"])
            )

            # Export CSV includes new diagnostic columns.
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_export_dir = Path(tmp_dir)
                with patch("app.services.audit_log_service.AUDIT_EXPORT_DIR", tmp_export_dir):
                    export_res = await audit_log_service.export_audit_logs(
                        AuditLogExportRequest(modules="角色管理,文件上传")
                    )
                    self.assertTrue(export_res["ready"])
                    self.assertEqual(export_res["count"], 2)
                    resolved_path = audit_log_service.resolve_export_file_path(export_res["filename"])
                    with resolved_path.open("r", encoding="utf-8-sig") as handle:
                        rows = list(csv.DictReader(handle))
                    self.assertEqual(len(rows), 2)
                    self.assertIn("请求追踪ID", rows[0])
                    self.assertIn("异常诊断摘要", rows[0])

                    with self.assertRaises(InvalidParameterError):
                        audit_log_service.resolve_export_file_path("../secret.csv")

            # Authorization & retention cleanup.
            normal_user = SimpleNamespace(id=2, is_superuser=False)
            superuser = SimpleNamespace(id=1, is_superuser=True)
            with self.assertRaises(AuthorizationError):
                await audit_log_service.delete_audit_log(recent_ok.id, actor=normal_user)

            await audit_log_service.delete_audit_log(recent_ok.id, actor=superuser)
            with self.assertRaises(RecordNotFoundError):
                await audit_log_service.delete_audit_log(recent_ok.id, actor=superuser)

            cleared = await audit_log_service.clear_audit_logs(days=7, actor=superuser)
            self.assertEqual(cleared, 1)
            remaining = await audit_log_service.list_audit_logs()
            self.assertEqual([item["id"] for item in remaining["data"]], [recent_warn.id])

        run_db_scenario(scenario())

    def test_user_uuid_backfill_and_uid_filtering_across_list_detail_and_export(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            admin_user = await User.create(
                uuid="qrw9yr6nwh",
                username="admin",
                nickname="管理员",
                password="hashed-password",
                is_active=True,
                is_superuser=True,
            )
            alice_user = await User.create(
                uuid="ab34cd56ef",
                username="alice",
                nickname="Alice",
                password="hashed-password",
                is_active=True,
                is_superuser=False,
            )

            admin_log = await AuditLog.create(
                request_id="req-uid-admin-01",
                user_id=admin_user.id,
                username=admin_user.username,
                module="角色管理",
                summary="查看角色列表",
                method="GET",
                path="/api/v1/role/list",
                status=200,
                response_code=200,
                response_time=12,
                ip_address="127.0.0.1",
                operation_type="查询",
                log_level="info",
            )
            alice_log = await AuditLog.create(
                request_id="req-uid-alice-02",
                user_id=alice_user.id,
                username=alice_user.username,
                module="用户管理",
                summary="查看用户列表",
                method="GET",
                path="/api/v1/user/list",
                status=200,
                response_code=200,
                response_time=15,
                ip_address="127.0.0.1",
                operation_type="查询",
                log_level="info",
            )
            orphan_log = await AuditLog.create(
                request_id="req-uid-deleted-03",
                user_id=99999,
                username="former_user",
                module="基础模块",
                summary="获取token",
                method="POST",
                path="/api/v1/base/access_token",
                status=200,
                response_code=200,
                response_time=20,
                ip_address="127.0.0.1",
                operation_type="登录",
                log_level="info",
            )
            anon_log = await AuditLog.create(
                request_id="req-uid-anon-04",
                user_id=0,
                username="",
                module="基础模块",
                summary="查看应用元信息",
                method="GET",
                path="/api/v1/base/app_meta",
                status=200,
                response_code=200,
                response_time=5,
                ip_address="127.0.0.1",
                operation_type="查询",
                log_level="info",
            )

            # 1. Batch backfill on list.
            all_logs = await audit_log_service.list_audit_logs(page_size=20)
            by_id = {row["id"]: row for row in all_logs["data"]}
            self.assertEqual(by_id[admin_log.id]["user_uuid"], "qrw9yr6nwh")
            self.assertEqual(by_id[alice_log.id]["user_uuid"], "ab34cd56ef")
            self.assertEqual(by_id[orphan_log.id]["user_uuid"], "")
            self.assertEqual(by_id[anon_log.id]["user_uuid"], "")

            # 2. Exact, partial, and case-insensitive UID filters.
            exact_res = await audit_log_service.list_audit_logs(user_uuid="qrw9yr6nwh")
            self.assertEqual(exact_res["total"], 1)
            self.assertEqual(exact_res["data"][0]["id"], admin_log.id)
            self.assertEqual(exact_res["data"][0]["user_uuid"], "qrw9yr6nwh")

            partial_res = await audit_log_service.list_audit_logs(user_uuid="AB34CD")
            self.assertEqual(partial_res["total"], 1)
            self.assertEqual(partial_res["data"][0]["id"], alice_log.id)

            # 3. Non-existent UID returns empty cleanly (no SQL IN () error).
            missing_res = await audit_log_service.list_audit_logs(user_uuid="no_such_uid")
            self.assertEqual(missing_res["total"], 0)
            self.assertEqual(missing_res["data"], [])

            # 4. Keyword search also matches by short UID.
            keyword_res = await audit_log_service.list_audit_logs(keyword="qrw9yr6nwh")
            self.assertEqual(keyword_res["total"], 1)
            self.assertEqual(keyword_res["data"][0]["id"], admin_log.id)

            # 5. Detail endpoint backfills user_uuid.
            detail = await audit_log_service.get_audit_log_detail(admin_log.id)
            self.assertEqual(detail["user_uuid"], "qrw9yr6nwh")
            orphan_detail = await audit_log_service.get_audit_log_detail(orphan_log.id)
            self.assertEqual(orphan_detail["user_uuid"], "")

            # 6. Export supports user_uuid filter and outputs 用户UID column.
            with tempfile.TemporaryDirectory() as tmp_dir:
                with patch("app.services.audit_log_service.AUDIT_EXPORT_DIR", Path(tmp_dir)):
                    export_res = await audit_log_service.export_audit_logs(
                        AuditLogExportRequest(user_uuid="qrw9yr6nwh")
                    )
                    self.assertEqual(export_res["count"], 1)
                    resolved_path = audit_log_service.resolve_export_file_path(export_res["filename"])
                    with resolved_path.open("r", encoding="utf-8-sig") as handle:
                        rows = list(csv.DictReader(handle))
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["用户UID"], "qrw9yr6nwh")
                    self.assertEqual(rows[0]["用户名"], "admin")

        run_db_scenario(scenario())

    def test_auditlog_list_route_passes_user_uuid_query_param(self) -> None:
        app = FastAPI()
        app.include_router(auditlog_router, prefix="/api/v1/auditlog")

        mock_list = AsyncMock(
            return_value={
                "data": [{"id": 1, "user_id": 1, "user_uuid": "qrw9yr6nwh", "username": "admin"}],
                "total": 1,
                "page_size": 50,
                "has_more": False,
                "next_cursor": None,
            }
        )
        with patch.object(audit_log_service, "list_audit_logs", new=mock_list):
            resp = TestClient(app).get("/api/v1/auditlog/list", params={"user_uuid": "qrw9yr6nwh", "page_size": 50})

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"][0]["user_uuid"], "qrw9yr6nwh")
        self.assertEqual(mock_list.await_args.kwargs["user_uuid"], "qrw9yr6nwh")


if __name__ == "__main__":
    unittest.main()

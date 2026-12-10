import re
import time
import uuid
from typing import Any
from urllib.parse import parse_qsl

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.routing import APIRoute, get_route_path
import orjson
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.ctx import CTX_REQUEST_ID, CTX_USER_ID, CTX_USER_NAME
from app.core.dependency import AuthControl
from app.core.exceptions import RateLimitError, RequestEntityTooLargeError, global_exception_handler
from app.models.admin import AuditLog
from app.repositories.api_repository import ApiRepository
from app.schemas.base import ApiResponse

from .bgtask import BgTasks

SPA_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https: http:; font-src 'self' data:; "
    "connect-src 'self' blob: data:; media-src 'self' blob: data: https: http:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
API_CONTENT_SECURITY_POLICY = "default-src 'none'; frame-ancestors 'none'"

MAX_JSON_REQUEST_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB
MAX_AUTH_REQUEST_BODY_BYTES = 64 * 1024  # 64 KiB for login/register JSON payloads
MAX_SINGLE_MULTIPART_BODY_BYTES = 12 * 1024 * 1024  # 12 MiB for single-file multipart uploads
MAX_MULTI_MULTIPART_BODY_BYTES = 105 * 1024 * 1024  # 105 MiB for multi-file multipart uploads
_AUTH_BODY_LIMIT_PATHS = frozenset({"/api/v1/base/access_token", "/api/v1/base/register"})


class SimpleBaseMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        token = await self.before_request(request)
        try:
            await self.app(request.scope, request.receive, send)
        finally:
            await self.after_request(request, token)

    async def before_request(self, request: Request):
        return None

    async def after_request(self, request: Request, token: Any = None):
        return None


class BackGroundTaskMiddleware(SimpleBaseMiddleware):
    async def before_request(self, request):
        return await BgTasks.init_bg_tasks_obj()

    async def after_request(self, request, token: Any = None):
        try:
            await BgTasks.execute_tasks()
        finally:
            BgTasks.reset_bg_tasks_obj(token)


class SecurityHeadersMiddleware:
    """Pure ASGI middleware attaching baseline HTTP security headers and API CSP to responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = (scope.get("path") or "").lower()
        is_api_or_health = (
            path == "/api" or path.startswith("/api/") or path == "/health" or path.startswith("/health/")
        )

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
                if is_api_or_health:
                    headers.setdefault("Content-Security-Policy", API_CONTENT_SECURITY_POLICY)
            await send(message)

        await self.app(scope, receive, send_wrapper)


class RequestBodyLimitMiddleware:
    """Pure ASGI middleware enforcing hard request body caps (Content-Length and streamed chunks)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    def _resolve_limit(path: str, content_type: str) -> int:
        normalized_path = (path or "").rstrip("/").lower()
        lowered_ct = (content_type or "").lower()
        if "multipart/form-data" in lowered_ct:
            if normalized_path == "/api/v1/upload/files":
                return MAX_MULTI_MULTIPART_BODY_BYTES
            return MAX_SINGLE_MULTIPART_BODY_BYTES
        if normalized_path in _AUTH_BODY_LIMIT_PATHS:
            return MAX_AUTH_REQUEST_BODY_BYTES
        return MAX_JSON_REQUEST_BODY_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path") or ""
        content_type = ""
        content_length_raw = ""
        for header_name, header_value in scope.get("headers") or ():
            lowered_name = header_name.lower()
            if lowered_name == b"content-type":
                content_type = header_value.decode("latin-1")
            elif lowered_name == b"content-length":
                content_length_raw = header_value.decode("latin-1").strip()

        limit = self._resolve_limit(path, content_type)
        if content_length_raw:
            try:
                declared_length = int(content_length_raw)
            except ValueError:
                response = ApiResponse.fail(msg="无效的 Content-Length 请求头", code=400)
                await response(scope, receive, send)
                return
            if declared_length < 0:
                response = ApiResponse.fail(msg="无效的 Content-Length 请求头", code=400)
                await response(scope, receive, send)
                return
            if declared_length > limit:
                response = ApiResponse.fail(msg="请求体大小超出限制", code=413)
                await response(scope, receive, send)
                return

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body") or b""
                if chunk:
                    received_bytes += len(chunk)
                    if received_bytes > limit:
                        raise RequestEntityTooLargeError()
            return message

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, send_wrapper)
        except RequestEntityTooLargeError as exc:
            if response_started:
                raise
            response = ApiResponse.fail(msg=exc.detail or "请求体大小超出限制", code=413)
            await response(scope, receive, send)


class ApiIpPreRateLimitMiddleware:
    """Pure ASGI pre-audit IP rate-limit guard for /api/* to protect against unauthenticated probe floods."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path") or ""
        if path == "/api" or path.startswith("/api/"):
            client_ip = AuthControl.get_client_ip(Request(scope))
            try:
                await AuthControl.enforce_ip_pre_rate_limit(client_ip)
            except RateLimitError as exc:
                response = ApiResponse.fail(msg=exc.detail or "请求过于频繁，请稍后再试", code=429)
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)


class IpWhitelistMiddleware:
    """Pure ASGI middleware enforcing global IP allowlist and lightweight multi-worker settings sync."""

    def __init__(self, app: ASGIApp, exempt_paths: list[str] | None = None) -> None:
        self.app = app
        self.exempt_paths = tuple(exempt_paths or ["/health"])

    def _is_exempt(self, path: str) -> bool:
        return any(path == exempt or path.startswith(f"{exempt.rstrip('/')}/") for exempt in self.exempt_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not self._is_exempt(path):
            from app.services.system_setting_service import system_setting_service

            await system_setting_service.sync_runtime_settings_if_stale(app=scope.get("app"))
            if AuthControl._ip_whitelist:
                request = Request(scope)
                client_ip = AuthControl.get_client_ip(request)
                if not AuthControl.check_ip_whitelist(client_ip):
                    response = ApiResponse.forbidden(msg="IP地址未授权访问")
                    await response(scope, receive, send)
                    return

        await self.app(scope, receive, send)


class UnhandledExceptionMiddleware:
    """Pure ASGI exception boundary placed inside CORS, RequestId, and AuditLog middlewares."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            if response_started:
                raise
            response = await global_exception_handler(Request(scope), exc)
            await response(scope, receive, send)


class DatabaseContextMiddleware:
    """Pure ASGI middleware that binds `TortoiseContext` for each HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        app_obj = scope.get("app")
        db_runtime = getattr(getattr(app_obj, "state", None), "db_runtime", None)
        if db_runtime is None:
            await self.app(scope, receive, send)
            return

        async with db_runtime.activate():
            await self.app(scope, receive, send)


class HttpAuditLogMiddleware:
    """Pure ASGI HTTP audit logging middleware with bounded capture and contextvars propagation."""

    sensitive_keys = {
        "password",
        "old_password",
        "new_password",
        "confirm_password",
        "confirm_new_password",
        "access_token",
        "refresh_token",
        "token",
        "authorization",
        "secret_key",
        "secret",
        "client_secret",
        "api_key",
        "private_key",
        "access_key_secret",
        "oss_access_key_id",
        "oss_access_key_secret",
        "minio_access_key",
        "minio_secret_key",
        "db_password",
        "redis_password",
        "cookie",
        "set_cookie",
    }
    _normalized_sensitive_keys = {
        "password",
        "oldpassword",
        "newpassword",
        "confirmpassword",
        "confirmnewpassword",
        "passwd",
        "pwd",
        "accesstoken",
        "refreshtoken",
        "token",
        "idtoken",
        "authorization",
        "secret",
        "secretkey",
        "clientsecret",
        "apikey",
        "privatekey",
        "accesskeysecret",
        "ossaccesskeyid",
        "ossaccesskeysecret",
        "minioaccesskey",
        "miniosecretkey",
        "dbpassword",
        "redispassword",
        "cookie",
        "setcookie",
    }
    _sensitive_raw_body_markers = (
        "/access_token",
        "/login",
        "/register",
        "/refresh_token",
        "/update_password",
        "/reset_password",
        "/system_settings/",
    )

    def __init__(self, app: ASGIApp, methods: list[str], exclude_paths: list[str]):
        self.app = app
        self.methods = methods
        self.exclude_paths = exclude_paths
        self.max_body_size = 1024 * 1024  # 1 MB response-body capture limit.
        self.max_request_capture_size = 64 * 1024  # 64 KB bounded request-body audit capture.
        self._exclude_prefixes = tuple(path.lower() for path in exclude_paths if path)

    def _is_sensitive_key(self, key: str) -> bool:
        lowered = key.lower()
        if lowered in self.sensitive_keys:
            return True
        normalized = re.sub(r"[^a-z0-9]", "", lowered)
        return normalized in self._normalized_sensitive_keys

    def redact_sensitive_data(self, value: Any) -> Any:
        if isinstance(value, dict):
            redacted = {}
            for key, item in value.items():
                if isinstance(key, str) and self._is_sensitive_key(key):
                    redacted[key] = "***REDACTED***"
                else:
                    redacted[key] = self.redact_sensitive_data(item)
            return redacted

        if isinstance(value, list):
            return [self.redact_sensitive_data(item) for item in value]

        return value

    @staticmethod
    def infer_operation_type(method: str, path: str) -> str:
        normalized_method = (method or "").upper()
        normalized_path = (path or "").rstrip("/").lower()

        if normalized_path.endswith(("/access_token", "/login")):
            return "登录"
        if normalized_path.endswith("/logout"):
            return "注销"
        if normalized_path.endswith("/register"):
            return "注册"
        if normalized_path.endswith("/refresh_token"):
            return "认证"
        if normalized_path.endswith("/upload_avatar") or (
            "/upload/" in normalized_path and normalized_method == "POST"
        ):
            return "上传"
        if normalized_path.endswith("/export"):
            return "导出"
        if normalized_path.endswith("/refresh") and normalized_method == "POST":
            return "同步"
        if normalized_method == "DELETE" or normalized_path.endswith(("/delete", "/batch_delete", "/clear")):
            return "删除"
        if (
            normalized_method in {"PUT", "PATCH"}
            or normalized_path.endswith(
                ("/update", "/update_password", "/update_profile", "/reset_password", "/set-public-acl")
            )
            or ("/system_settings/" in normalized_path and normalized_method == "POST")
        ):
            return "更新"
        if normalized_method == "POST":
            return "创建"
        if normalized_method == "GET":
            return "查询"
        return "其他"

    @staticmethod
    def resolve_log_level(status_code: int) -> str:
        if 200 <= status_code < 300:
            return "info"
        if 300 <= status_code < 500:
            return "warning"
        return "error"

    _diagnostic_request_headers = (
        "content-type",
        "content-length",
        "accept",
        "origin",
        "referer",
        "host",
        "accept-language",
        "cache-control",
        "sec-ch-ua",
        "sec-ch-ua-platform",
        "sec-ch-ua-mobile",
        "x-request-id",
        "x-forwarded-for",
        "x-real-ip",
        "x-forwarded-proto",
        "x-requested-with",
    )
    _diagnostic_response_headers = (
        "content-type",
        "content-length",
        "x-request-id",
        "location",
        "cache-control",
    )

    def extract_query_params(self, request: Request) -> dict[str, Any] | None:
        items = list(request.query_params.multi_items())
        if not items:
            return None
        grouped: dict[str, list[str]] = {}
        for key, value in items:
            grouped.setdefault(key, []).append(value)
        return {key: (values[0] if len(values) == 1 else values) for key, values in grouped.items()}

    def _parse_captured_request_body(
        self,
        body_bytes: bytes,
        *,
        content_type: str,
        path: str,
        truncated: bool = False,
    ) -> Any:
        lowered_ct = (content_type or "").lower()
        if "multipart/form-data" in lowered_ct:
            return {"multipart": True, "message": "Multipart upload body omitted from audit log"}
        if truncated:
            return {"truncated": True, "message": "Request body too large to log"}
        if not body_bytes:
            return None

        is_sensitive_route = any(marker in (path or "").lower() for marker in self._sensitive_raw_body_markers)

        if "application/json" in lowered_ct:
            try:
                body = orjson.loads(body_bytes)
                if isinstance(body, dict):
                    normalized: dict[str, Any] = {}
                    for k, v in body.items():
                        if hasattr(v, "filename"):
                            normalized[k] = v.filename
                        elif isinstance(v, list) and v and hasattr(v[0], "filename"):
                            normalized[k] = [file.filename for file in v]
                        else:
                            normalized[k] = v
                    return normalized
                return body
            except (orjson.JSONDecodeError, ValueError):
                if is_sensitive_route:
                    return {"raw_body": "***REDACTED***"}
                return {"raw_body": body_bytes.decode("utf-8", errors="replace")[:1000]}

        if "application/x-www-form-urlencoded" in lowered_ct:
            parsed_pairs = parse_qsl(body_bytes.decode("utf-8", errors="replace"), keep_blank_values=True)
            grouped: dict[str, Any] = {}
            for k, v in parsed_pairs:
                if k in grouped:
                    if isinstance(grouped[k], list):
                        grouped[k].append(v)
                    else:
                        grouped[k] = [grouped[k], v]
                else:
                    grouped[k] = v
            return grouped

        if is_sensitive_route:
            return {"raw_body": "***REDACTED***"}
        return {"raw_body": body_bytes.decode("utf-8", errors="replace")[:1000]}

    async def extract_request_body(self, request: Request) -> Any:
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None

        content_type = request.headers.get("content-type", "").lower()
        if "multipart/form-data" in content_type:
            return {"multipart": True, "message": "Multipart upload body omitted from audit log"}

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > self.max_request_capture_size:
                    return {"truncated": True, "message": "Request body too large to log"}
            except ValueError:
                pass

        try:
            chunks: list[bytes] = []
            total = 0
            truncated = False
            async for chunk in request.stream():
                if not chunk:
                    continue
                total += len(chunk)
                if total > self.max_request_capture_size:
                    truncated = True
                    chunks.clear()
                    break
                chunks.append(chunk)
            return self._parse_captured_request_body(
                b"".join(chunks),
                content_type=content_type,
                path=request.url.path,
                truncated=truncated,
            )
        except Exception as exc:
            return {"parse_error": str(exc)[:200]}

    def extract_request_headers(self, request: Request) -> dict[str, str]:
        snapshot: dict[str, str] = {}
        for name in self._diagnostic_request_headers:
            val = request.headers.get(name)
            if val:
                snapshot[name] = val[:256]

        auth_val = request.headers.get("authorization")
        if auth_val:
            scheme, _, _ = auth_val.partition(" ")
            snapshot["authorization"] = f"{scheme} ***REDACTED***" if scheme else "***REDACTED***"

        if request.headers.get("cookie"):
            snapshot["cookie"] = "***REDACTED***"

        return snapshot

    def extract_response_headers(self, response: Response) -> dict[str, str]:
        snapshot: dict[str, str] = {}
        for name in self._diagnostic_response_headers:
            val = response.headers.get(name)
            if val:
                snapshot[name] = val[:256]
        if response.headers.get("set-cookie"):
            snapshot["set-cookie"] = "***REDACTED***"
        return snapshot

    @staticmethod
    def extract_response_outcome(status_code: int, response_body: Any) -> tuple[int, str]:
        biz_code = status_code
        error_msg = ""
        if isinstance(response_body, dict) and not response_body.get("truncated"):
            raw_code = response_body.get("code")
            if isinstance(raw_code, int):
                biz_code = raw_code
            if status_code >= 400 or biz_code >= 400:
                candidate = (
                    response_body.get("msg")
                    or response_body.get("detail")
                    or response_body.get("error")
                    or response_body.get("message")
                )
                if candidate is not None:
                    error_msg = str(candidate).strip()[:500]
        return biz_code, error_msg

    async def get_request_args(self, request: Request) -> dict:
        """Return merged query + body arguments for backward-compatible callers."""
        merged: dict[str, Any] = {}
        query_params = self.extract_query_params(request)
        if query_params:
            merged.update(query_params)
        body = await self.extract_request_body(request)
        if isinstance(body, dict):
            merged.update(body)
        elif body is not None:
            merged["body"] = body
        return merged

    async def get_response_body(self, request: Request, response: Response) -> Any:
        """Return the response body while handling large payloads efficiently."""
        # Check Content-Length to avoid processing oversized responses.
        content_length = response.headers.get("content-length")
        if content_length and int(content_length) > self.max_body_size:
            return {"truncated": True, "message": "Response too large to log"}

        content_type = (response.headers.get("content-type") or "").lower()
        if content_type.startswith(("image/", "audio/", "video/", "font/")):
            return {"truncated": True, "message": f"Binary response skipped: {content_type}"}
        if any(
            marker in content_type
            for marker in (
                "application/octet-stream",
                "application/pdf",
                "application/zip",
                "application/vnd",
                "multipart/",
            )
        ):
            return {"truncated": True, "message": f"Binary response skipped: {content_type}"}

        try:
            # Read the response body (unwrap BaseHTTPMiddleware JSON body_iterator when needed).
            if hasattr(response, "body"):
                body = response.body
            elif hasattr(response, "body_iterator") and "json" in content_type:
                chunks: list[bytes] = []
                total_bytes = 0
                too_large = False
                async for chunk in response.body_iterator:
                    chunk_bytes = chunk if isinstance(chunk, bytes) else str(chunk).encode("utf-8")
                    total_bytes += len(chunk_bytes)
                    if total_bytes > self.max_body_size:
                        too_large = True
                    chunks.append(chunk_bytes)

                async def replay_body_iterator():
                    for item in chunks:
                        yield item

                response.body_iterator = replay_body_iterator()
                if too_large:
                    return {"truncated": True, "message": "Response too large to log"}
                body = b"".join(chunks)
            else:
                return {"truncated": True, "message": "Streaming response skipped"}

            if isinstance(body, bytes) and len(body) > self.max_body_size:
                return {"truncated": True, "message": "Response too large to log"}

            # Parse the response body.
            return await self.lenient_json(body)
        except Exception as e:
            return {"error": f"Response parsing error: {str(e)[:200]}"}

    async def lenient_json(self, v: Any) -> Any:
        """Parse JSON leniently while reducing unnecessary async overhead."""
        if v is None:
            return {}

        # Handle byte strings.
        if isinstance(v, bytes):
            try:
                v = v.decode("utf-8", errors="replace")
            except Exception:
                return {"raw_content": "Binary content"}

        # Handle regular strings.
        if isinstance(v, str):
            if not v or v.isspace():
                return {}

            try:
                # Parse small strings inline without extra async overhead.
                if len(v) < 10000:  # Handle payloads smaller than 10 KB inline.
                    return orjson.loads(v)

                # Parse large strings in a worker thread.
                import asyncio

                result = await asyncio.to_thread(orjson.loads, v)
                return result
            except (orjson.JSONDecodeError, ValueError, TypeError):
                # If parsing fails, return a truncated raw preview.
                preview = str(v)[:100] + ("..." if len(str(v)) > 100 else "")
                return {"raw_content": preview}

        # Return non-string values as-is.
        return v

    @staticmethod
    def _resolve_api_route(request: Request) -> Any:
        fastapi_scope = request.scope.get("fastapi")
        effective_context = fastapi_scope.get("effective_route_context") if isinstance(fastapi_scope, dict) else None
        if (
            effective_context is not None
            and isinstance(getattr(effective_context, "original_route", None), APIRoute)
            and request.method in (effective_context.methods or ())
        ):
            return effective_context

        app: FastAPI | None = request.scope.get("app")
        if app is None or not hasattr(app, "routes"):
            return None

        route_path = get_route_path(request.scope)
        for route in ApiRepository.get_cached_app_routes(app):
            if route.path_regex and route.path_regex.match(route_path) and request.method in (route.methods or ()):
                return route

        return None

    async def get_request_log(self, request: Request, response: Response) -> dict:
        """Build audit-log data from the request and response with optimized route matching."""
        client_ip = AuthControl.get_client_ip(request) if request.client else ""
        request_id = CTX_REQUEST_ID.get() or request.headers.get("x-request-id", "") or ""
        data = {
            "request_id": request_id[:64],
            "path": (request.url.path or "")[:255],
            "route_path": "",
            "status": response.status_code,
            "method": (request.method or "")[:10],
            "module": "",
            "summary": "",
            "user_id": 0,
            "username": "",
            "ip_address": (client_ip or "")[:64],
            "user_agent": (request.headers.get("user-agent", "") or "")[:512],
            "operation_type": self.infer_operation_type(request.method, request.url.path)[:32],
            "log_level": self.resolve_log_level(response.status_code)[:16],
        }

        # Resolve route metadata (including routes nested via FastAPI include_router).
        matched_route = self._resolve_api_route(request)
        if matched_route is not None:
            data["module"] = ",".join(str(tag) for tag in (matched_route.tags or ()))[:64]
            data["summary"] = ApiRepository.require_route_summary(matched_route)[:128]
            data["route_path"] = str(getattr(matched_route, "path_format", "") or "")[:255]

        # Attach user information when available.
        user_obj = getattr(request.state, "current_user", None)
        if user_obj:
            data["user_id"] = int(user_obj.id)
            data["username"] = str(user_obj.username or "")[:64]
        else:
            audit_user_id = getattr(request.state, "audit_user_id", 0)
            audit_username = getattr(request.state, "audit_username", "")
            if audit_user_id:
                data["user_id"] = int(audit_user_id)
            if audit_username:
                data["username"] = str(audit_username)[:64]
            elif data["path"].rstrip("/").lower().endswith(("/access_token", "/login", "/register")):
                body_payload = getattr(request.state, "request_body", None)
                if not isinstance(body_payload, dict):
                    body_payload = getattr(request.state, "request_args", None)
                if isinstance(body_payload, dict):
                    candidate_username = body_payload.get("username")
                    if isinstance(candidate_username, str) and candidate_username.strip():
                        data["username"] = candidate_username.strip()[:64]

        return data

    async def should_skip_log(self, request: Request) -> bool:
        """Return whether audit logging should be skipped using anchored prefix/exact matching."""
        if request.method not in self.methods:
            return True

        path = (request.url.path or "").lower()
        for prefix in self._exclude_prefixes:
            if prefix.endswith("/"):
                if path.startswith(prefix):
                    return True
            elif path == prefix or path.startswith(f"{prefix}/"):
                return True

        # When production SPAStaticFiles is mounted at /, skip non-API frontend route/asset GETs.
        if self._exclude_prefixes and not path.startswith("/api/"):
            app_obj = request.scope.get("app")
            if app_obj is not None and any(getattr(r, "name", None) == "frontend" for r in getattr(app_obj, "routes", ())):
                return True

        return False

    async def before_request(self, request: Request):
        """Handle request preprocessing."""
        if await self.should_skip_log(request):
            request.state.skip_audit_log = True
            return

        request.state.query_params = self.extract_query_params(request)
        request.state.request_body = await self.extract_request_body(request)
        request.state.request_headers = self.extract_request_headers(request)

    def safe_serialize(self, obj: Any) -> Any:
        """
        Safely serialize an object so complex values can be converted to JSON.

        Args:
            obj: Object to serialize.

        Returns:
            A JSON-safe representation of the object.
        """
        if obj is None:
            return None

        # Handle primitive types.
        if isinstance(obj, (str, int, float, bool)):
            return obj

        # Handle lists.
        if isinstance(obj, list):
            return [self.safe_serialize(item) for item in obj]

        # Handle dictionaries.
        if isinstance(obj, dict):
            return {k: self.safe_serialize(v) for k, v in obj.items()}

        # Handle other complex objects.
        try:
            # Try to serialize the object via `__dict__`.
            if hasattr(obj, "__dict__"):
                return {"_type": obj.__class__.__name__, **self.safe_serialize(obj.__dict__)}

            # Fall back to the string representation.
            return str(obj)
        except Exception:
            # Return the object type name when serialization fails completely.
            return f"<Non-serializable object: {obj.__class__.__name__}>"

    async def after_request(self, request: Request, response: Response, process_time: int):
        """Handle post-response processing."""
        if getattr(request.state, "skip_audit_log", False):
            return response

        data = await self.get_request_log(request=request, response=response)
        data["response_time"] = process_time

        query_params = getattr(request.state, "query_params", None)
        request_body = getattr(request.state, "request_body", None)
        request_headers = getattr(request.state, "request_headers", None) or {}

        data["query_params"] = (
            self.redact_sensitive_data(self.safe_serialize(query_params)) if query_params is not None else None
        )
        data["request_body"] = (
            self.redact_sensitive_data(self.safe_serialize(request_body)) if request_body is not None else None
        )
        data["request_headers"] = self.safe_serialize(request_headers)

        raw_response_body = await self.get_response_body(request, response)
        serialized_response_body = self.redact_sensitive_data(self.safe_serialize(raw_response_body))
        response_code, error_msg = self.extract_response_outcome(response.status_code, serialized_response_body)

        data["response_body"] = serialized_response_body
        data["response_headers"] = self.extract_response_headers(response)
        data["response_code"] = response_code
        data["error_msg"] = error_msg

        await BgTasks.add_task(AuditLog.create, **data)

        return response

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pure ASGI entrypoint that captures bounded request/response payloads without BaseHTTPMiddleware task isolation."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        if await self.should_skip_log(request):
            await self.app(scope, receive, send)
            return

        start_perf = time.perf_counter()
        query_params = self.extract_query_params(request)
        request_headers = self.extract_request_headers(request)
        content_type = request.headers.get("content-type", "").lower()
        is_write_method = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        is_multipart = "multipart/form-data" in content_type
        content_length_raw = request.headers.get("content-length")
        declared_too_large = False
        if content_length_raw:
            try:
                declared_too_large = int(content_length_raw) > self.max_request_capture_size
            except ValueError:
                declared_too_large = False

        should_capture_req_body = is_write_method and not is_multipart and not declared_too_large
        req_chunks: list[bytes] = []
        req_total = 0
        req_truncated = declared_too_large
        replay_messages: list[Message] = []
        upstream_exhausted = False

        # For small non-multipart payloads (<= 64KB), read bounded chunks upfront so routes that
        # never read request.body() (e.g., rejected auth/RBAC or path-only POSTs) are still audited,
        # without ever buffering large payloads or multipart uploads into memory.
        if should_capture_req_body:
            while True:
                msg = await receive()
                replay_messages.append(msg)
                if msg["type"] == "http.request":
                    chunk = msg.get("body") or b""
                    if chunk:
                        req_total += len(chunk)
                        if req_total <= self.max_request_capture_size:
                            req_chunks.append(chunk)
                        else:
                            req_truncated = True
                            req_chunks.clear()
                            break
                    if not msg.get("more_body", False):
                        upstream_exhausted = True
                        break
                else:
                    upstream_exhausted = True
                    break

        replay_idx = 0

        async def receive_wrapper() -> Message:
            nonlocal replay_idx
            if replay_idx < len(replay_messages):
                msg = replay_messages[replay_idx]
                replay_idx += 1
                return msg
            if upstream_exhausted:
                return {"type": "http.request", "body": b"", "more_body": False}
            return await receive()

        response_status = 500
        response_headers_raw: list[tuple[bytes, bytes]] = []
        resp_chunks: list[bytes] = []
        resp_total = 0
        resp_truncated = False
        resp_skip_binary = False
        resp_content_type = ""

        async def send_wrapper(message: Message) -> None:
            nonlocal response_status, response_headers_raw, resp_total, resp_truncated, resp_skip_binary, resp_content_type
            if message["type"] == "http.response.start":
                response_status = int(message.get("status", 500))
                response_headers_raw = list(message.get("headers") or ())
                hdr_map = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in response_headers_raw}
                resp_content_type = (hdr_map.get("content-type") or "").lower()
                cl_str = hdr_map.get("content-length")
                if cl_str:
                    try:
                        if int(cl_str) > self.max_body_size:
                            resp_truncated = True
                    except ValueError:
                        pass
                if resp_content_type.startswith(("image/", "audio/", "video/", "font/")) or any(
                    marker in resp_content_type
                    for marker in (
                        "application/octet-stream",
                        "application/pdf",
                        "application/zip",
                        "application/vnd",
                        "multipart/",
                    )
                ):
                    resp_skip_binary = True
            elif message["type"] == "http.response.body":
                if not resp_truncated and not resp_skip_binary:
                    chunk = message.get("body") or b""
                    if chunk:
                        resp_total += len(chunk)
                        if resp_total <= self.max_body_size:
                            resp_chunks.append(chunk)
                        else:
                            resp_truncated = True
                            resp_chunks.clear()
            await send(message)

        await self.app(scope, receive_wrapper, send_wrapper)

        process_time = max(0, round((time.perf_counter() - start_perf) * 1000))
        req_body_parsed = (
            self._parse_captured_request_body(
                b"".join(req_chunks),
                content_type=content_type,
                path=request.url.path,
                truncated=req_truncated,
            )
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}
            else None
        )
        request.state.query_params = query_params
        request.state.request_body = req_body_parsed
        request.state.request_headers = request_headers

        # Reconstruct lightweight Response wrapper for helper compatibility.
        resp_headers_dict = {k.decode("latin-1"): v.decode("latin-1") for k, v in response_headers_raw}
        response_stub = Response(status_code=response_status, headers=resp_headers_dict)
        if resp_skip_binary:
            raw_response_body: Any = {"truncated": True, "message": f"Binary response skipped: {resp_content_type}"}
        elif resp_truncated:
            raw_response_body = {"truncated": True, "message": "Response too large to log"}
        else:
            raw_response_body = await self.lenient_json(b"".join(resp_chunks))

        data = await self.get_request_log(request=request, response=response_stub)
        data["response_time"] = process_time
        data["query_params"] = (
            self.redact_sensitive_data(self.safe_serialize(query_params)) if query_params is not None else None
        )
        data["request_body"] = (
            self.redact_sensitive_data(self.safe_serialize(req_body_parsed)) if req_body_parsed is not None else None
        )
        data["request_headers"] = self.safe_serialize(request_headers)

        serialized_response_body = self.redact_sensitive_data(self.safe_serialize(raw_response_body))
        response_code, error_msg = self.extract_response_outcome(response_status, serialized_response_body)
        data["response_body"] = serialized_response_body
        data["response_headers"] = self.extract_response_headers(response_stub)
        data["response_code"] = response_code
        data["error_msg"] = error_msg

        # Avoid storing large attacker-supplied payloads from unauthenticated 404 probe scans.
        if response_status == 404 and data.get("user_id", 0) == 0:
            data["query_params"] = None
            data["request_body"] = None
            data["response_body"] = None

        await BgTasks.add_task(AuditLog.create, **data)


_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestIdMiddleware:
    """Pure ASGI middleware propagating a sanitized X-Request-Id via contextvars and echoing it on responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = ""
        for header_name, header_value in scope.get("headers") or ():
            if header_name.lower() == b"x-request-id":
                incoming = header_value.decode("latin-1").strip()
                break

        request_id = incoming if _REQUEST_ID_PATTERN.match(incoming) else uuid.uuid4().hex[:16]
        token = CTX_REQUEST_ID.set(request_id)
        user_id_token = CTX_USER_ID.set(0)
        user_name_token = CTX_USER_NAME.set("")

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-Id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            CTX_REQUEST_ID.reset(token)
            CTX_USER_ID.reset(user_id_token)
            CTX_USER_NAME.reset(user_name_token)

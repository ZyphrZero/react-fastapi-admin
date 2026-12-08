import re
import time
import uuid
from typing import Any

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.routing import APIRoute, get_route_path
import orjson
from starlette.datastructures import MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.ctx import CTX_REQUEST_ID, CTX_USER_ID, CTX_USER_NAME
from app.core.dependency import AuthControl
from app.models.admin import AuditLog
from app.repositories.api_repository import ApiRepository

from .bgtask import BgTasks


class SimpleBaseMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)

        response = await self.before_request(request) or self.app
        await response(request.scope, request.receive, send)
        await self.after_request(request)

    async def before_request(self, request: Request):
        return self.app

    async def after_request(self, request: Request):
        return None


class BackGroundTaskMiddleware(SimpleBaseMiddleware):
    async def before_request(self, request):
        await BgTasks.init_bg_tasks_obj()

    async def after_request(self, request):
        await BgTasks.execute_tasks()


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


class HttpAuditLogMiddleware(BaseHTTPMiddleware):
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
        "oss_access_key_secret",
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
        "ossaccesskeysecret",
        "cookie",
        "setcookie",
    }

    def __init__(self, app, methods: list[str], exclude_paths: list[str]):
        super().__init__(app)
        self.methods = methods
        self.exclude_paths = exclude_paths
        self.max_body_size = 1024 * 1024  # 1 MB response-body size limit.
        # Compile regular expressions up front for better performance.
        self.exclude_paths_regex = [re.compile(path, re.I) for path in exclude_paths]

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

    async def extract_request_body(self, request: Request) -> Any:
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None

        try:
            body_bytes = await request.body()
            if not body_bytes:
                return None

            content_type = request.headers.get("content-type", "").lower()
            if "application/json" in content_type:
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
                    return {"raw_body": body_bytes.decode("utf-8", errors="replace")[:1000]}

            if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
                try:
                    form = await request.form()
                    form_payload: dict[str, Any] = {}
                    for k, v in form.items():
                        if hasattr(v, "filename") and hasattr(v, "size"):
                            form_payload[k] = {
                                "filename": getattr(v, "filename", "unknown"),
                                "content_type": getattr(v, "content_type", "unknown"),
                                "size": getattr(v, "size", 0),
                            }
                        else:
                            form_payload[k] = str(v)
                    return form_payload
                except Exception as exc:
                    return {"form_parse_error": str(exc)[:200]}

            return {"raw_body": body_bytes.decode("utf-8", errors="replace")[:1000]}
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
                    chunks.append(chunk_bytes)
                    total_bytes += len(chunk_bytes)
                    if total_bytes > self.max_body_size:
                        too_large = True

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
        """Return whether audit logging should be skipped for the request."""
        # Check the request method.
        if request.method not in self.methods:
            return True

        # Check excluded paths.
        path = request.url.path
        for pattern in self.exclude_paths_regex:
            if pattern.search(path):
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

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Handle request dispatch."""
        start_perf = time.perf_counter()
        await self.before_request(request)
        response = await call_next(request)
        process_time = max(0, round((time.perf_counter() - start_perf) * 1000))
        await self.after_request(request, response, process_time)
        return response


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

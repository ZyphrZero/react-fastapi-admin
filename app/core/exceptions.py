from typing import Optional, Dict, Any
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.schemas.base import ApiResponse
from app.utils.log_control import logger


class SettingNotFound(Exception):
    """Configuration file not found."""

    pass


class CustomHTTPException(HTTPException):
    """Custom HTTP exception supporting extra error data."""

    def __init__(
        self,
        status_code: int,
        detail: Optional[str] = None,
        headers: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.data = data


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """
    HTTP exception handler that returns a unified response shape.
    """
    status_code = exc.status_code
    detail = exc.detail
    data = getattr(exc, "data", None)

    # Record exception details.
    logger.warning(f"HTTP exception - status_code: {status_code}, detail: {detail}, path: {request.url.path}")

    # Return the appropriate response by status code, preserving RFC headers such as Allow / WWW-Authenticate.
    if status_code == 401:
        response = ApiResponse.unauthorized(msg=detail, data=data)
    elif status_code == 403:
        response = ApiResponse.forbidden(msg=detail, data=data)
    elif status_code == 404:
        response = ApiResponse.not_found(msg=detail, data=data)
    elif status_code == 422:
        response = ApiResponse.validation_error(msg=detail, data=data)
    elif status_code == 429:
        response = ApiResponse.fail(msg=detail, code=429, data=data)
    elif 400 <= status_code < 500:
        response = ApiResponse.fail(msg=detail, code=status_code, data=data)
    else:
        response = ApiResponse.error(msg=detail, code=status_code, data=data)

    if exc.headers:
        for header_name, header_value in exc.headers.items():
            response.headers[header_name] = header_value
    return response


async def starlette_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """
    Starlette HTTP exception handler.
    """
    return await http_exception_handler(
        request,
        HTTPException(status_code=exc.status_code, detail=exc.detail, headers=getattr(exc, "headers", None)),
    )


async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Global exception handler for uncaught exceptions.
    """
    logger.opt(exception=exc).error(f"Unhandled exception on {request.method} {request.url.path}: {type(exc).__name__}")
    return ApiResponse.error(msg="服务器内部错误", data=None)


# Optional field-name mapping for 422 validation messages.
VALIDATION_FIELD_LABELS: dict[str, str] = {}

VALIDATION_TYPE_MESSAGES = {
    "string_pattern_mismatch": "格式不正确",
    "string_too_short": "长度不足",
    "string_too_long": "长度超限",
    "missing": "为必填项，不能为空",
    "value_error": "取值无效",
    "int_parsing": "应为数字",
    "bool_parsing": "应为布尔值",
    "json_invalid": "应为合法 JSON",
}


def _validation_message(errors: list) -> str:
    """Format FastAPI/Pydantic validation errors into readable Chinese text."""
    parts: list[str] = []
    for err in errors[:3]:
        field_path = ".".join(str(loc) for loc in err.get("loc", []) if str(loc) != "body")
        label = VALIDATION_FIELD_LABELS.get(field_path, field_path or "请求参数")
        err_type = err.get("type")
        raw_msg = str(err.get("msg") or "").strip()
        if err_type == "value_error" and raw_msg:
            reason = raw_msg.removeprefix("Value error, ").strip() or "取值无效"
        else:
            reason = VALIDATION_TYPE_MESSAGES.get(err_type, "不正确")
        parts.append(f"「{label}」{reason}")
    return "请求参数有误：" + "；".join(parts) + "。请检查后重试"


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Convert 422 RequestValidationError responses into unified readable Chinese payloads."""
    message = _validation_message(exc.errors())
    logger.warning(f"Validation error - path: {request.url.path}, message: {message}")
    return ApiResponse.validation_error(msg=message, data=None)


# Exception handler mapping.
exception_handlers = {
    HTTPException: http_exception_handler,
    StarletteHTTPException: starlette_exception_handler,
    RequestValidationError: validation_exception_handler,
    Exception: global_exception_handler,
}


# Authentication-related exceptions.
class AuthenticationError(CustomHTTPException):
    """Authentication error."""

    def __init__(self, detail: str = "认证失败", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=401, detail=detail, data=data)


class AuthorizationError(CustomHTTPException):
    """Authorization error."""

    def __init__(self, detail: str = "权限不足", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=403, detail=detail, data=data)


class RateLimitError(CustomHTTPException):
    """Rate-limit error."""

    def __init__(self, detail: str = "请求过于频繁", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=429, detail=detail, data=data)


class ValidationError(CustomHTTPException):
    """Validation error."""

    def __init__(self, detail: str = "数据验证失败", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=422, detail=detail, data=data)


# CRUD-related exceptions.
class RecordNotFoundError(CustomHTTPException):
    """Record not found error."""

    def __init__(self, detail: str = "记录不存在", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=404, detail=detail, data=data)


class RecordAlreadyExistsError(CustomHTTPException):
    """Record already exists error."""

    def __init__(self, detail: str = "记录已存在", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=409, detail=detail, data=data)


class InvalidParameterError(CustomHTTPException):
    """Invalid parameter error."""

    def __init__(self, detail: str = "参数无效", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=400, detail=detail, data=data)


class RequestEntityTooLargeError(CustomHTTPException):
    """Request body size limit exceeded (HTTP 413)."""

    def __init__(self, detail: str = "请求体大小超出限制", data: Optional[Dict[str, Any]] = None):
        super().__init__(status_code=413, detail=detail, data=data)

from fastapi import FastAPI
from fastapi.middleware import Middleware
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.exceptions import exception_handlers
from app.settings.config import settings
from app.utils.log_control import AccessLogMiddleware

from .middlewares import (
    ApiIpPreRateLimitMiddleware,
    BackGroundTaskMiddleware,
    DatabaseContextMiddleware,
    HttpAuditLogMiddleware,
    IpWhitelistMiddleware,
    RequestBodyLimitMiddleware,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
    UnhandledExceptionMiddleware,
)


def make_middlewares() -> list[Middleware]:
    middleware = [
        Middleware(RequestIdMiddleware),
        Middleware(SecurityHeadersMiddleware),
        Middleware(
            CORSMiddleware,
            allow_origins=settings.CORS_ORIGINS,
            allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
            allow_methods=settings.CORS_ALLOW_METHODS,
            allow_headers=settings.CORS_ALLOW_HEADERS,
        ),
        Middleware(DatabaseContextMiddleware),
        Middleware(IpWhitelistMiddleware, exempt_paths=["/health"]),
        Middleware(RequestBodyLimitMiddleware),
        Middleware(ApiIpPreRateLimitMiddleware),
        Middleware(BackGroundTaskMiddleware),
        Middleware(
            AccessLogMiddleware,
            skip_paths=["/docs", "/redoc", "/openapi.json", "/favicon.ico", "/static/", "/assets/", "/health"],
        ),
        Middleware(
            HttpAuditLogMiddleware,
            methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
            exclude_paths=[
                "/health",
                "/docs",
                "/redoc",
                "/openapi.json",
                "/favicon.ico",
                "/static/",
                "/assets/",
                "/api/v1/auditlog/list",
                "/api/v1/auditlog/detail",
                "/api/v1/auditlog/statistics",
            ],
        ),
        Middleware(UnhandledExceptionMiddleware),
    ]

    return middleware


def register_exceptions(app: FastAPI) -> None:
    """注册异常处理器。"""
    for exception_type, handler in exception_handlers.items():
        app.add_exception_handler(exception_type, handler)


def register_routers(app: FastAPI, prefix: str = "/api") -> None:
    """注册所有 API 路由。"""
    app.include_router(api_router, prefix=prefix)

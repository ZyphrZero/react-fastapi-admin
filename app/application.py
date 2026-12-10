import asyncio
import atexit
from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.db_runtime import DatabaseRuntime
from app.core.exceptions import CustomHTTPException
from app.core.init_app import make_middlewares, register_exceptions, register_routers
from app.core.middlewares import SPA_CONTENT_SECURITY_POLICY
from app.repositories.api_repository import ApiRepository
from app.schemas.base import Success
from app.services import health_service, system_setting_service
from app.settings import settings
from app.utils.log_control import init_logging, logger
from app.utils.minio_utils import StorageUnavailableError, get_storage
from app.utils.redis_utils import close_common_redis_client


mimetypes.add_type("image/webp", ".webp")

_INLINE_STATIC_IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})
_HEALTH_DEPS_CACHE_TTL_SECONDS = 2.0


def _is_inline_static_image_path(lower_path: str) -> bool:
    normalized = f"/{lower_path.lstrip('/')}"
    if "/avatar/" not in normalized and "/image/" not in normalized:
        return False
    return Path(lower_path).suffix.lower() in _INLINE_STATIC_IMAGE_EXTS


class SafeStaticFiles(StaticFiles):
    """StaticFiles variant that blocks .log files, enforces nosniff/sandbox CSP, and forces attachment on non-images."""

    async def get_response(self, path: str, scope):
        lower_path = path.replace("\\", "/").lstrip("/").lower()
        if lower_path.endswith(".log"):
            raise StarletteHTTPException(status_code=404, detail="Not Found")

        response = await super().get_response(path, scope)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'none'; script-src 'none'; sandbox",
        )
        if not _is_inline_static_image_path(lower_path):
            response.headers.setdefault("Content-Disposition", "attachment")
        return response


class SPAStaticFiles(StaticFiles):
    """StaticFiles variant that falls back to index.html for SPA routes while returning 404 for unknown API/static paths."""

    async def get_response(self, path: str, scope):
        normalized = path.replace("\\", "/").lstrip("/")
        if normalized == "api" or normalized.startswith("api/") or normalized == "static" or normalized.startswith("static/"):
            raise StarletteHTTPException(status_code=404, detail="Not Found")

        try:
            response = await super().get_response(path, scope)
            if normalized.startswith("assets/"):
                response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
            elif normalized in {"", ".", "index.html"}:
                response.headers.setdefault("Cache-Control", "no-cache")
                response.headers.setdefault("Content-Security-Policy", SPA_CONTENT_SECURITY_POLICY)
            return response
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            if scope.get("method") not in {"GET", "HEAD"}:
                raise
            if "." in Path(path).name:
                raise
            index_response = await super().get_response("index.html", scope)
            index_response.headers.setdefault("Cache-Control", "no-cache")
            index_response.headers.setdefault("Content-Security-Policy", SPA_CONTENT_SECURITY_POLICY)
            return index_response


def get_frontend_dist_path() -> Path:
    """Return the built frontend distribution path."""
    return settings.BASE_DIR / "web" / "dist"


def _start_embedded_taskiq() -> None:
    """Lazily import and start embedded TaskIQ worker and scheduler."""
    from app.taskiq import start_taskiq_scheduler, start_taskiq_worker

    start_taskiq_worker()
    start_taskiq_scheduler()


def _stop_embedded_taskiq() -> None:
    """Lazily stop embedded TaskIQ worker and scheduler; safe to call multiple times."""
    from app.taskiq import stop_taskiq_scheduler, stop_taskiq_worker

    stop_taskiq_worker()
    stop_taskiq_scheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    init_logging()
    logger.info(f"Starting application in environment: {settings.APP_ENV}")
    app.state.db_runtime = DatabaseRuntime()

    try:
        await app.state.db_runtime.initialize()
        async with app.state.db_runtime.activate():
            await system_setting_service.initialize_runtime_settings(app=app)
            logger.info("Runtime settings initialized")
            if settings.MINIO_ENABLED:
                try:
                    await get_storage().ensure_buckets()
                    logger.info("MinIO buckets ensured")
                except StorageUnavailableError as exc:
                    logger.warning(f"MinIO buckets ensure failed, starting in degraded mode: {exc}")
        if settings.TASKIQ_AUTOSTART:
            atexit.register(_stop_embedded_taskiq)
            _start_embedded_taskiq()
        logger.info("Application startup completed")
    except Exception as exc:
        logger.error(f"Application startup failed: {exc}")
        if settings.TASKIQ_AUTOSTART:
            await asyncio.to_thread(_stop_embedded_taskiq)
        db_runtime = getattr(app.state, "db_runtime", None)
        if db_runtime is not None:
            try:
                await asyncio.shield(db_runtime.close())
            except Exception:
                pass
        try:
            await close_common_redis_client()
        except Exception:
            pass
        raise

    try:
        yield
    except asyncio.CancelledError:
        logger.warning("Application execution was cancelled; shutting down...")
    finally:
        logger.info("Shutting down application...")
        if settings.TASKIQ_AUTOSTART:
            await asyncio.to_thread(_stop_embedded_taskiq)
        try:
            await asyncio.shield(close_common_redis_client())
        except Exception:
            pass
        db_runtime = getattr(app.state, "db_runtime", None)
        if db_runtime is not None:
            try:
                await asyncio.shield(db_runtime.close())
            except Exception:
                pass


def create_app() -> FastAPI:
    frontend_dist_path = get_frontend_dist_path()
    frontend_index_path = frontend_dist_path / "index.html"
    docs_enabled = not settings.is_production

    app = FastAPI(
        title=settings.APP_TITLE,
        description=settings.APP_DESCRIPTION,
        version=settings.VERSION,
        openapi_url="/openapi.json" if docs_enabled else None,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        swagger_ui_parameters={"persistAuthorization": True},
        middleware=make_middlewares(),
        lifespan=lifespan,
        redirect_slashes=False,
    )
    register_exceptions(app)
    register_routers(app, prefix="/api")

    app.mount("/static", SafeStaticFiles(directory=settings.storage_root_path, check_dir=False), name="static")

    @app.get("/health", summary="健康检查")
    async def health():
        return {
            "status": "ok",
            "app": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "environment": settings.APP_ENV,
        }

    deps_cache_lock = asyncio.Lock()
    deps_cache_state: dict[str, object] = {"deps": None, "at": 0.0}

    @app.get("/health/deps", summary="依赖健康检查", openapi_extra={"skip_api_catalog": True})
    async def health_deps():
        now = time.monotonic()
        cached_deps = deps_cache_state["deps"]
        if isinstance(cached_deps, dict) and now - float(deps_cache_state["at"]) < _HEALTH_DEPS_CACHE_TTL_SECONDS:
            deps = dict(cached_deps)
        else:
            async with deps_cache_lock:
                now = time.monotonic()
                cached_deps = deps_cache_state["deps"]
                if (
                    isinstance(cached_deps, dict)
                    and now - float(deps_cache_state["at"]) < _HEALTH_DEPS_CACHE_TTL_SECONDS
                ):
                    deps = dict(cached_deps)
                else:
                    deps = await health_service.collect_deps_health()
                    deps_cache_state["deps"] = dict(deps)
                    deps_cache_state["at"] = time.monotonic()
        if "err" in deps.values():
            raise CustomHTTPException(status_code=503, detail="部分依赖不可用", data=deps)
        return Success(data=deps)

    if settings.is_production and frontend_index_path.exists():
        logger.info(f"Frontend bundle detected at: {frontend_dist_path}")
        app.mount("/", SPAStaticFiles(directory=frontend_dist_path, html=True), name="frontend")
    else:
        logger.info(
            f"Frontend bundle unavailable for runtime mode; root will serve fallback "
            f"(env={settings.APP_ENV}, path={frontend_dist_path})"
        )

        @app.get("/", summary="根路径重定向")
        async def root():
            if not docs_enabled:
                return {"status": "ok", "app": settings.PROJECT_NAME, "version": settings.VERSION}
            return RedirectResponse(url="/docs")

    ApiRepository.validate_route_summaries(app.routes)
    return app

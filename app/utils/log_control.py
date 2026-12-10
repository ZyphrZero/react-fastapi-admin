#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Logging control module.
Provides a unified logging system built on loguru, including logging setup and access log middleware.
"""

import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from loguru import logger
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.ctx import CTX_REQUEST_ID, CTX_TASK_RUN_ID
from app.settings import settings

_SIZE_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}
_SIZE_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(B|KB|MB|GB)\s*$", re.IGNORECASE)


def _strip_log_control_chars(value: str) -> str:
    """Strip ASCII control chars (CR, LF, ESC, NUL, DEL) to prevent log forging and terminal escape injection."""
    if not value:
        return ""
    return "".join(ch for ch in value if ord(ch) >= 0x20 and ord(ch) != 0x7F)


def _parse_size_bytes(size_spec: str) -> int | None:
    match = _SIZE_PATTERN.match(str(size_spec or ""))
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2).upper()
    return max(1024, int(amount * _SIZE_UNITS[unit]))


def _build_combined_rotation(time_spec: str, max_file_size: str):
    """Combine size-based and time-based rotation so LOG_MAX_FILE_SIZE is enforced alongside LOG_ROTATION."""
    max_bytes = _parse_size_bytes(max_file_size)
    normalized_time = str(time_spec or "").strip()
    if not max_bytes:
        return normalized_time or "1 day"

    # Support daily clock time (HH:MM) or day/hour intervals combined with max file size.
    clock_match = re.fullmatch(r"(\d{2}):(\d{2})", normalized_time)
    interval_match = re.fullmatch(r"(\d+)\s*(day|days|hour|hours|minute|minutes)", normalized_time, re.IGNORECASE)
    if not clock_match and not interval_match:
        return normalized_time or f"{max_bytes} B"

    state: dict[str, datetime | None] = {"next_rotation": None}

    def _compute_next(now: datetime) -> datetime:
        if clock_match:
            target = now.replace(hour=int(clock_match.group(1)), minute=int(clock_match.group(2)), second=0, microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            return target
        assert interval_match is not None
        qty = int(interval_match.group(1))
        unit = interval_match.group(2).lower()
        if unit.startswith("day"):
            return now + timedelta(days=qty)
        if unit.startswith("hour"):
            return now + timedelta(hours=qty)
        return now + timedelta(minutes=qty)

    def _should_rotate(message, file) -> bool:
        file.seek(0, os.SEEK_END)
        if file.tell() + len(message.encode("utf-8", errors="ignore")) >= max_bytes:
            return True
        now = message.record["time"].replace(tzinfo=None)
        if state["next_rotation"] is None:
            state["next_rotation"] = _compute_next(now)
            return False
        if now >= state["next_rotation"]:
            state["next_rotation"] = _compute_next(now)
            return True
        return False

    return _should_rotate


def _console_sink(message: str) -> None:
    stream = sys.stderr
    try:
        stream.write(message)
    except UnicodeEncodeError:
        encoding = stream.encoding or "utf-8"
        stream.write(message.encode(encoding, errors="replace").decode(encoding, errors="replace"))
    stream.flush()


class LogManager:
    """Log manager responsible for application-wide logging configuration."""

    def __init__(self):
        # Whether logging has already been configured.
        self._is_configured = False

    def get_log_config(self) -> dict:
        """Return the effective log configuration honoring runtime/env settings across all environments."""
        return {
            "log_dir": str(settings.logs_path),
            "log_retention_days": settings.LOG_RETENTION_DAYS,
            "log_rotation": settings.LOG_ROTATION,
            "debug_mode": False if settings.is_production else settings.DEBUG,
            "max_file_size": settings.LOG_MAX_FILE_SIZE,
        }

    def setup_logger(self, force: bool = False, **kwargs):
        """
        Configure the application logger safely (validates log directory before removing existing handlers).
        """
        if self._is_configured and not force:
            return logger

        config = self.get_log_config()
        config.update(kwargs)

        # Validate & create the log directory BEFORE stripping active sinks so invalid config never silences logging.
        log_path = Path(config["log_dir"])
        log_path.mkdir(parents=True, exist_ok=True)
        rotation_rule = _build_combined_rotation(config["log_rotation"], config["max_file_size"])
        retention_rule = f"{config['log_retention_days']} days"
        log_level = "DEBUG" if config["debug_mode"] else "INFO"

        # Use Loguru dynamic date placeholders + PID suffix on multi-worker Linux to prevent rotation races.
        pid_suffix = f"_p{os.getpid()}" if (sys.platform != "win32" and (settings.SERVER_WORKERS or 0) > 1) else ""
        log_file = log_path / f"{{time:YYYY-MM-DD}}{pid_suffix}.log"
        error_log_file = log_path / f"error_{{time:YYYY-MM-DD}}{pid_suffix}.log"

        def _context_patcher(record):
            record["extra"].setdefault("request_id", CTX_REQUEST_ID.get() or "-")
            record["extra"].setdefault("task_run_id", CTX_TASK_RUN_ID.get() or "-")

        console_format = (
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "[<magenta>{extra[request_id]}</magenta>] "
            "<level>{message}</level>"
        )
        file_format = (
            "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | "
            "[{extra[request_id]}] [{extra[task_run_id]}] {message}"
        )

        # Remove old handlers only after inputs and directory are validated.
        logger.remove()
        self._is_configured = False
        logger.configure(patcher=_context_patcher)

        logger.add(
            sink=_console_sink,
            format=console_format,
            level=log_level,
            colorize=True,
            backtrace=True,
            diagnose=config["debug_mode"],
        )

        logger.add(
            sink=str(log_file),
            rotation=rotation_rule,
            retention=retention_rule,
            format=file_format,
            level=log_level,
            encoding="utf-8",
            backtrace=True,
            diagnose=config["debug_mode"],
            enqueue=True,
            compression="zip",
        )

        logger.add(
            sink=str(error_log_file),
            rotation=rotation_rule,
            retention=retention_rule,
            format=file_format,
            level="ERROR",
            encoding="utf-8",
            backtrace=True,
            diagnose=config["debug_mode"],
            enqueue=True,
            compression="zip",
        )

        self._is_configured = True

        logger.info(f"Logging system configured - environment: {settings.APP_ENV}")
        logger.info(f"Log directory: {config['log_dir']}")
        logger.info(f"Debug mode: {config['debug_mode']}")
        logger.info(f"Log retention days: {config['log_retention_days']}")

        return logger


class AccessLogMiddleware:
    """
    Pure ASGI HTTP access log middleware that respects runtime `LOG_ENABLE_ACCESS_LOG` dynamically.
    """

    def __init__(self, app: Optional[ASGIApp], skip_paths: Optional[list[str]] = None):
        self.app = app
        self.skip_paths = skip_paths or ["/docs", "/redoc", "/openapi.json", "/favicon.ico"]
        self._skip_prefixes = tuple(path.lower() for path in self.skip_paths if path)

    def should_skip_logging(self, path: str) -> bool:
        """Return whether logging should be skipped using anchored prefix/exact matching."""
        normalized = (path or "").lower()
        for prefix in self._skip_prefixes:
            if prefix.endswith("/"):
                if normalized.startswith(prefix):
                    return True
            elif normalized == prefix or normalized.startswith(f"{prefix}/"):
                return True
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not settings.LOG_ENABLE_ACCESS_LOG:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if self.should_skip_logging(path):
            await self.app(scope, receive, send)
            return

        from app.core.dependency import AuthControl

        start_time = time.perf_counter()
        client_host = AuthControl.get_client_ip(Request(scope))
        method = scope.get("method", "")
        # Omit raw query string so tokens/credentials in query parameters are never written to access logs.
        logged_target = _strip_log_control_chars(path)[:256]

        user_agent = ""
        for header_name, header_value in scope.get("headers") or ():
            if header_name.lower() == b"user-agent":
                user_agent = _strip_log_control_chars(header_value.decode("latin-1"))
                break

        status_code: Optional[int] = None

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            process_time = time.perf_counter() - start_time
            logger.error(
                f"HTTP ERROR | "
                f"{client_host} | "
                f"{method} | "
                f"{logged_target} | "
                f"{process_time:.3f}s | "
                f"Exception: {str(exc)}"
            )
            raise

        process_time = time.perf_counter() - start_time
        resolved_status = status_code if status_code is not None else 500
        log_message = (
            f"HTTP {resolved_status} | "
            f"{client_host} | "
            f"{method} | "
            f"{logged_target} | "
            f"{process_time:.3f}s | "
            f"UA: {user_agent[:100]}"
        )

        if resolved_status >= 500:
            logger.error(log_message)
        elif resolved_status >= 400:
            logger.warning(log_message)
        else:
            logger.info(log_message)


# Global log manager instance.
log_manager = LogManager()


def init_logging():
    """
    Initialize the logging system.
    Called during application startup.
    """
    log_manager.setup_logger()

    # Record startup information.
    logger.info("=" * 50)
    logger.info(f"{settings.APP_TITLE} is starting...")
    logger.info(f"Environment: {settings.APP_ENV}")
    logger.info(f"Debug mode: {settings.DEBUG}")
    logger.info(f"Project root: {settings.BASE_DIR}")
    logger.info(f"Log directory: {settings.logs_path}")
    logger.info("=" * 50)

    return logger


def get_logger(name: Optional[str] = None):
    """
    Return a configured logger.

    Args:
        name: Logger name.

    Returns:
        The configured logger.
    """
    if not log_manager._is_configured:
        log_manager.setup_logger()

    if name:
        return logger.bind(name=name)
    return logger


# Convenience logging helpers.
def log_info(message: str, **kwargs):
    """Log an info message."""
    logger.info(message, **kwargs)


def log_warning(message: str, **kwargs):
    """Log a warning message."""
    logger.warning(message, **kwargs)


def log_error(message: str, **kwargs):
    """Log an error message."""
    logger.error(message, **kwargs)


def log_debug(message: str, **kwargs):
    """Log a debug message."""
    logger.debug(message, **kwargs)


def log_exception(message: str, **kwargs):
    """Log an exception message."""
    logger.exception(message, **kwargs)


def log_critical(message: str, **kwargs):
    """Log a critical message."""
    logger.critical(message, **kwargs)

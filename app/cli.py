from __future__ import annotations

import argparse
import asyncio
import os
import platform
import socket
import sys
from collections.abc import Awaitable, Callable, Sequence

from granian import Granian
from granian.http import HTTP1Settings, HTTP2Settings

from app.core.bootstrap import bootstrap_database, refresh_api_metadata, seed_base_data, sync_default_role_permissions
from app.core.db_runtime import DatabaseRuntime
from app.settings import settings
from app.settings.reload_config import RELOAD_CONFIG
from app.utils.log_control import init_logging, logger


AsyncOperation = Callable[[], Awaitable[None]]


async def run_with_database_context(operation: AsyncOperation) -> None:
    runtime = DatabaseRuntime()
    await runtime.initialize()

    try:
        async with runtime.activate():
            await operation()
    finally:
        await runtime.close()


def ensure_bind_address_available(host: str, port: int) -> None:
    """Fail fast if another process already holds the target port (including Windows 127.0.0.1 shadowing of 0.0.0.0)."""
    try:
        candidates = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return

    checked: set[tuple[int, tuple]] = set()
    for family, socktype, proto, _, sockaddr in candidates:
        key = (family, sockaddr)
        if key in checked:
            continue
        checked.add(key)

        with socket.socket(family, socktype, proto) as sock:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            elif hasattr(socket, "SO_REUSEADDR"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(sockaddr)
            except OSError as exc:
                raise RuntimeError(
                    f"端口 {port} 已被其他进程占用（{host}:{port} 无法独占绑定，"
                    f"Windows 下常见于其他程序占用了 127.0.0.1:{port}）。"
                    f"请关闭占用进程，或在 .env 中修改 PORT 后重试。"
                ) from exc


def serve() -> None:
    ensure_bind_address_available(settings.HOST, settings.PORT)
    server_options = build_server_options()
    Granian(
        "app.asgi:app",
        interface="asgi",
        address=settings.HOST,
        port=settings.PORT,
        reload=settings.server_reload_enabled,
        http1_settings=HTTP1Settings(header_read_timeout=10000, max_buffer_size=65536),
        http2_settings=HTTP2Settings(max_headers_size=65536),
        **server_options,
        **RELOAD_CONFIG,
    ).serve()


def build_server_options() -> dict[str, int]:
    current_platform = platform.system().lower()

    if current_platform == "windows" or settings.DB_CONNECTION == "sqlite" or settings.server_reload_enabled:
        return {"workers": 1}

    configured_workers = settings.SERVER_WORKERS
    if configured_workers is not None:
        workers = max(1, configured_workers)
    elif current_platform == "linux":
        workers = min(4, max(1, os.cpu_count() or 1))
    else:
        workers = 1

    if current_platform == "linux":
        return {
            "workers": workers,
            "runtime_threads": 2,
            "runtime_blocking_threads": 2,
            "blocking_threads": 2,
        }

    return {"workers": workers}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Project operations entrypoint")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("serve", help="Start the ASGI service")

    db_parser = subparsers.add_parser("db", help="Database and metadata operations")
    db_subparsers = db_parser.add_subparsers(dest="db_command", required=True)
    db_subparsers.add_parser("upgrade", help="Apply committed database migrations")
    db_subparsers.add_parser("seed", help="Seed default roles, admin user, and baseline permissions")
    db_subparsers.add_parser("sync", help="Sync API catalog from declared application routes")

    subparsers.add_parser("bootstrap", help="Apply migrations, seed baseline data, and refresh API catalog")
    return parser


async def seed_application_data() -> None:
    await seed_base_data()
    await sync_default_role_permissions()


async def bootstrap_application_data() -> None:
    await seed_base_data()
    await refresh_api_metadata()
    await sync_default_role_permissions()


async def execute_async_command(args: argparse.Namespace) -> int:
    init_logging()
    command_label = args.command if args.command != "db" else f"db {args.db_command}"

    try:
        if args.command == "db" and args.db_command == "upgrade":
            await bootstrap_database()
        elif args.command == "db" and args.db_command == "seed":
            await run_with_database_context(seed_application_data)
        elif args.command == "db" and args.db_command == "sync":
            await run_with_database_context(refresh_api_metadata)
        elif args.command == "bootstrap":
            await bootstrap_database()
            await run_with_database_context(bootstrap_application_data)
        else:
            raise ValueError(f"Unsupported command: {command_label}")
    except Exception:
        logger.exception(f"Operations command failed: {command_label}")
        return 1

    logger.info(f"Operations command completed: {command_label}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "serve":
        try:
            serve()
        except RuntimeError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        return 0

    return asyncio.run(execute_async_command(args))


__all__ = ["build_parser", "ensure_bind_address_available", "main", "serve"]

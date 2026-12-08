"""Optional TaskIQ broker/scheduler setup and embedded dev worker lifecycle helpers."""

from __future__ import annotations

import errno
import os
import socket
import subprocess
import sys
import tempfile
import threading
from typing import Optional
from urllib.parse import quote

import orjson

try:
    from taskiq import TaskiqEvents, TaskiqScheduler, TaskiqState
    from taskiq.schedule_sources import LabelScheduleSource
    from taskiq_redis import ListQueueBroker, RedisAsyncResultBackend
except ImportError as exc:
    raise RuntimeError(
        'TaskIQ 支持未安装，请先安装可选依赖: uv sync --extra taskiq 或 pip install ".[taskiq]"'
    ) from exc

from tortoise.context import set_global_context

from app.core.db_runtime import DatabaseRuntime
from app.settings.config import settings
from app.tasks.taskiq_config import TASK_MODULES
from app.utils.log_control import logger
from app.utils.redis_utils import close_common_redis_client


def get_redis_url(db_number: Optional[int] = None) -> str:
    """Build a URL-escaped Redis connection URL for TaskIQ broker/result backend."""
    redis_host = settings.REDIS_HOST
    redis_port = settings.REDIS_PORT
    redis_password = settings.REDIS_PASSWORD
    redis_db = settings.REDIS_DB if db_number is None else db_number

    if redis_password:
        encoded_password = quote(redis_password, safe="")
        return f"redis://:{encoded_password}@{redis_host}:{redis_port}/{redis_db}"
    return f"redis://{redis_host}:{redis_port}/{redis_db}"


result_backend = RedisAsyncResultBackend(
    redis_url=get_redis_url(settings.taskiq_result_db),
    result_ex_time=3600,
)

broker = ListQueueBroker(
    url=get_redis_url(),
    queue_name=settings.taskiq_queue_name,
).with_result_backend(result_backend)


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def _on_worker_startup(state: TaskiqState) -> None:
    """Initialize one shared TortoiseContext for the worker process event loop."""
    runtime = DatabaseRuntime()
    context = await runtime.initialize()
    set_global_context(context)
    state.db_runtime = runtime
    logger.info("TaskIQ worker 数据库上下文初始化完成")


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def _on_worker_shutdown(state: TaskiqState) -> None:
    """Release shared DB and Redis resources cleanly when the worker exits."""
    runtime = getattr(state, "db_runtime", None)
    if runtime is not None:
        try:
            await runtime.close()
        except Exception as exc:
            logger.debug(f"关闭 TaskIQ worker 数据库连接异常（可忽略）: {exc}")
    try:
        await close_common_redis_client()
    except Exception as exc:
        logger.debug(f"关闭 TaskIQ worker Redis 客户端异常（可忽略）: {exc}")


scheduler = TaskiqScheduler(
    broker=broker,
    sources=[LabelScheduleSource(broker)],
)

_worker_thread = None
_worker_process = None
_scheduler_thread = None
_scheduler_process = None
_scheduler_lock_acquired = False

_project_slug = settings.PROJECT_NAME.lower().replace(" ", "-")
_scheduler_lock_path = os.path.join(tempfile.gettempdir(), f"{_project_slug}_taskiq_scheduler.lock")


def _is_process_alive(pid: int) -> bool:
    """Check whether a local process exists without sending a termination signal."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as exc:
        if getattr(exc, "winerror", None) == 87 or exc.errno == errno.ESRCH:
            return False
        raise
    except SystemError:
        if sys.platform == "win32":
            return False
        raise


def _read_scheduler_lock_owner() -> dict:
    """Read scheduler lock owner metadata while staying compatible with pid-only lock files."""
    try:
        with open(_scheduler_lock_path, "r", encoding="utf-8") as lock_file:
            raw_owner = lock_file.read().strip()
    except OSError:
        return {"pid": 0, "hostname": ""}

    if not raw_owner:
        return {"pid": 0, "hostname": ""}

    try:
        owner = orjson.loads(raw_owner)
        return {
            "pid": int(owner.get("pid") or 0),
            "hostname": str(owner.get("hostname") or ""),
        }
    except (orjson.JSONDecodeError, TypeError, ValueError):
        try:
            return {"pid": int(raw_owner), "hostname": ""}
        except ValueError:
            return {"pid": 0, "hostname": ""}


def _is_scheduler_lock_owner_alive(owner: dict) -> bool:
    owner_hostname = owner.get("hostname")
    if owner_hostname and owner_hostname != socket.gethostname():
        return False
    return _is_process_alive(int(owner.get("pid") or 0))


def _try_acquire_scheduler_lock() -> bool:
    """Acquire a project-scoped host lock so only one worker spawns TaskIQ scheduler."""
    global _scheduler_lock_acquired

    while True:
        try:
            lock_fd = os.open(_scheduler_lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(lock_fd, "w", encoding="utf-8") as lock_file:
                lock_file.write(orjson.dumps({"pid": os.getpid(), "hostname": socket.gethostname()}).decode("utf-8"))
            _scheduler_lock_acquired = True
            return True
        except FileExistsError:
            owner = _read_scheduler_lock_owner()
            if _is_scheduler_lock_owner_alive(owner):
                logger.info(f"TaskIQ scheduler 已由进程 {owner['pid']} 启动，当前进程跳过启动")
                return False
            try:
                os.remove(_scheduler_lock_path)
                logger.warning(f"清理 TaskIQ scheduler 过期锁文件: {_scheduler_lock_path}, owner={owner}")
            except FileNotFoundError:
                continue
            except OSError as exc:
                logger.warning(f"TaskIQ scheduler 锁文件被占用，当前进程跳过启动: {exc}")
                return False


def _release_scheduler_lock() -> None:
    global _scheduler_lock_acquired
    if not _scheduler_lock_acquired:
        return
    try:
        os.remove(_scheduler_lock_path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning(f"释放 TaskIQ scheduler 锁文件失败: {exc}")
    finally:
        _scheduler_lock_acquired = False


def start_taskiq_worker(workers: Optional[int] = None) -> None:
    """Start an embedded TaskIQ async worker subprocess."""
    global _worker_thread, _worker_process

    if _worker_thread is not None and _worker_thread.is_alive():
        logger.warning("TaskIQ worker 已经在运行中")
        return

    if workers is None:
        workers = 1 if sys.platform == "win32" else settings.TASKIQ_WORKERS

    def run_worker():
        global _worker_process
        try:
            logger.info("正在启动 TaskIQ worker...")
            cmd = [
                sys.executable,
                "-m",
                "taskiq",
                "worker",
                "app.taskiq.broker:broker",
                *TASK_MODULES,
                f"--workers={workers}",
                "--ack-type=when_executed",
                "--max-tasks-per-child=1000",
                "--log-level=INFO",
            ]
            child_env = dict(os.environ, PYTHONIOENCODING="utf-8:replace")
            _worker_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=child_env,
                bufsize=1,
            )
            logger.info(f"TaskIQ worker 启动成功 (workers={workers}, queue={settings.taskiq_queue_name})")
            for line in _worker_process.stdout:
                if line.strip():
                    logger.info(f"[TaskIQ Worker] {line.strip()}")
        except Exception as exc:
            logger.error(f"TaskIQ worker 启动失败: {exc}")

    _worker_thread = threading.Thread(target=run_worker, daemon=True, name="TaskiqWorkerThread")
    _worker_thread.start()


def stop_taskiq_worker(timeout: int = 30) -> None:
    """Stop the embedded TaskIQ worker subprocess gracefully."""
    global _worker_thread, _worker_process

    try:
        if _worker_process is not None:
            logger.info("正在关闭 TaskIQ worker...")
            _worker_process.terminate()
            try:
                _worker_process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning("TaskIQ worker 关闭超时，强制终止")
                _worker_process.kill()
                _worker_process.wait()
            _worker_process = None

        if _worker_thread is not None and _worker_thread.is_alive():
            _worker_thread.join(timeout=5)
            _worker_thread = None
    except Exception as exc:
        logger.error(f"关闭 TaskIQ worker 时出错: {exc}")


def start_taskiq_scheduler() -> None:
    """Start an embedded TaskIQ scheduler guarded by a host lock."""
    global _scheduler_thread, _scheduler_process

    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        logger.warning("TaskIQ scheduler 已经在运行中")
        return

    if not _try_acquire_scheduler_lock():
        return

    def run_scheduler():
        global _scheduler_process
        try:
            logger.info("正在启动 TaskIQ scheduler...")
            cmd = [
                sys.executable,
                "-m",
                "taskiq",
                "scheduler",
                "app.taskiq.broker:scheduler",
                *TASK_MODULES,
                "--log-level=INFO",
            ]
            child_env = dict(os.environ, PYTHONIOENCODING="utf-8:replace")
            _scheduler_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=child_env,
                bufsize=1,
            )
            logger.info("TaskIQ scheduler 启动成功")
            for line in _scheduler_process.stdout:
                if line.strip():
                    logger.info(f"[TaskIQ Scheduler] {line.strip()}")
        except Exception as exc:
            logger.error(f"TaskIQ scheduler 启动失败: {exc}")
        finally:
            _release_scheduler_lock()

    _scheduler_thread = threading.Thread(target=run_scheduler, daemon=True, name="TaskiqSchedulerThread")
    _scheduler_thread.start()


def stop_taskiq_scheduler(timeout: int = 30) -> None:
    """Stop the embedded TaskIQ scheduler subprocess gracefully."""
    global _scheduler_thread, _scheduler_process

    try:
        if _scheduler_process is not None:
            logger.info("正在关闭 TaskIQ scheduler...")
            _scheduler_process.terminate()
            try:
                _scheduler_process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning("TaskIQ scheduler 关闭超时，强制终止")
                _scheduler_process.kill()
                _scheduler_process.wait()
            _scheduler_process = None
            _release_scheduler_lock()

        if _scheduler_thread is not None and _scheduler_thread.is_alive():
            _scheduler_thread.join(timeout=5)
            _scheduler_thread = None
    except Exception as exc:
        logger.error(f"关闭 TaskIQ scheduler 时出错: {exc}")

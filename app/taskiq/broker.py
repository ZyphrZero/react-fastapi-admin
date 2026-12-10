"""Optional TaskIQ broker/scheduler setup and embedded dev worker lifecycle helpers."""

from __future__ import annotations

import errno
import os
import re
import socket
import subprocess
import sys
import threading
import uuid
from typing import Optional
from urllib.parse import quote

import orjson

try:
    from taskiq import TaskiqEvents, TaskiqMiddleware, TaskiqScheduler, TaskiqState
    from taskiq.schedule_sources import LabelScheduleSource
    from taskiq.serializers import JSONSerializer
    from taskiq_redis import ListQueueBroker, RedisAsyncResultBackend
except ImportError as exc:
    raise RuntimeError(
        'TaskIQ 支持未安装，请先安装可选依赖: uv sync --extra taskiq 或 pip install ".[taskiq]"'
    ) from exc

from tortoise.context import set_global_context

from app.core.ctx import CTX_TASK_RUN_ID
from app.core.db_runtime import DatabaseRuntime
from app.services import system_setting_service
from app.settings.config import settings
from app.tasks.taskiq_config import TASK_MODULES
from app.utils.log_control import init_logging, logger
from app.utils.redis_utils import close_common_redis_client


class _TaskRunIdMiddleware(TaskiqMiddleware):
    """Bind a per-execution task_run_id into CTX_TASK_RUN_ID for correlated worker logs."""

    def pre_execute(self, message):
        task_id = getattr(message, "task_id", None) or uuid.uuid4().hex[:16]
        token = CTX_TASK_RUN_ID.set(str(task_id)[:32])
        message.labels["_task_run_id_token"] = token
        return message

    def post_execute(self, message, result):
        token = message.labels.pop("_task_run_id_token", None)
        if token is not None:
            try:
                CTX_TASK_RUN_ID.reset(token)
            except Exception:
                pass
        return None


def get_redis_url(db_number: Optional[int] = None) -> str:
    """Build a URL-escaped Redis connection URL for TaskIQ broker/result backend."""
    redis_host = settings.REDIS_HOST
    redis_port = settings.REDIS_PORT
    redis_password = settings.REDIS_PASSWORD
    redis_db = settings.REDIS_DB if db_number is None else db_number
    scheme = "rediss" if settings.REDIS_SSL else "redis"

    if redis_password:
        encoded_password = quote(redis_password, safe="")
        return f"{scheme}://:{encoded_password}@{redis_host}:{redis_port}/{redis_db}"
    return f"{scheme}://{redis_host}:{redis_port}/{redis_db}"


result_backend = RedisAsyncResultBackend(
    redis_url=get_redis_url(settings.taskiq_result_db),
    result_ex_time=3600,
    serializer=JSONSerializer(),
)

broker = (
    ListQueueBroker(
        url=get_redis_url(),
        queue_name=settings.taskiq_queue_name,
    )
    .with_result_backend(result_backend)
    .with_middlewares(_TaskRunIdMiddleware())
)


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def _on_worker_startup(state: TaskiqState) -> None:
    """Initialize logging, TortoiseContext, and DB-backed runtime settings for standalone TaskIQ workers."""
    init_logging()
    runtime = DatabaseRuntime()
    context = await runtime.initialize()
    set_global_context(context)
    state.db_runtime = runtime
    try:
        async with runtime.activate():
            await system_setting_service.initialize_runtime_settings()
    except Exception as exc:
        logger.warning(f"TaskIQ worker 初始化运行时配置失败（使用默认环境变量）: {exc}")
    logger.info("TaskIQ worker 数据库上下文与运行时配置初始化完成")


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
_worker_lock_acquired = False
_scheduler_thread = None
_scheduler_process = None
_scheduler_lock_acquired = False

_project_slug = re.sub(r"[^a-z0-9._-]+", "-", settings.PROJECT_NAME.lower().replace(" ", "-")).strip("-") or "app"
_runtime_lock_dir = str(settings.BASE_DIR / ".runtime")
_scheduler_lock_path = os.path.join(_runtime_lock_dir, f"{_project_slug}_taskiq_scheduler.lock")
_worker_lock_path = os.path.join(_runtime_lock_dir, f"{_project_slug}_taskiq_worker.lock")


def _ensure_lock_dir(lock_path: str) -> None:
    parent = os.path.dirname(lock_path)
    if not parent:
        return
    os.makedirs(parent, mode=0o700, exist_ok=True)
    if sys.platform != "win32":
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass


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


def _read_lock_owner(lock_path: str) -> dict:
    """Read lock owner metadata while staying compatible with pid-only lock files."""
    if os.path.islink(lock_path):
        return {"pid": 0, "hostname": ""}
    try:
        with open(lock_path, "r", encoding="utf-8") as lock_file:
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


def _read_scheduler_lock_owner() -> dict:
    return _read_lock_owner(_scheduler_lock_path)


def _is_scheduler_lock_owner_alive(owner: dict) -> bool:
    owner_hostname = owner.get("hostname")
    if owner_hostname and owner_hostname != socket.gethostname():
        return False
    return _is_process_alive(int(owner.get("pid") or 0))


def _try_acquire_host_lock(lock_path: str, label: str) -> bool:
    """Acquire a project-scoped host lock safely without unlinking another worker's live lock."""
    _ensure_lock_dir(lock_path)
    open_flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    for _ in range(5):
        try:
            lock_fd = os.open(lock_path, open_flags, 0o600)
            with os.fdopen(lock_fd, "w", encoding="utf-8") as lock_file:
                lock_file.write(orjson.dumps({"pid": os.getpid(), "hostname": socket.gethostname()}).decode("utf-8"))
            return True
        except FileExistsError:
            owner = _read_lock_owner(lock_path)
            if _is_scheduler_lock_owner_alive(owner):
                logger.info(f"{label} 已由进程 {owner['pid']} 启动，当前进程跳过启动")
                return False
            # Atomically move stale lock aside before removing so we cannot unlink a newly created peer lock.
            stale_path = f"{lock_path}.stale.{os.getpid()}.{uuid.uuid4().hex[:6]}"
            try:
                os.replace(lock_path, stale_path)
                try:
                    os.remove(stale_path)
                except OSError:
                    pass
                logger.warning(f"清理 {label} 过期锁文件: {lock_path}, owner={owner}")
            except FileNotFoundError:
                continue
            except OSError as exc:
                logger.warning(f"{label} 锁文件被占用，当前进程跳过启动: {exc}")
                return False
    return False


def _release_host_lock(lock_path: str, label: str) -> None:
    try:
        owner = _read_lock_owner(lock_path)
        if owner.get("pid") in {0, os.getpid()}:
            os.remove(lock_path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning(f"释放 {label} 锁文件失败: {exc}")


def _try_acquire_scheduler_lock() -> bool:
    global _scheduler_lock_acquired
    if _try_acquire_host_lock(_scheduler_lock_path, "TaskIQ scheduler"):
        _scheduler_lock_acquired = True
        return True
    return False


def _release_scheduler_lock() -> None:
    global _scheduler_lock_acquired
    if not _scheduler_lock_acquired:
        return
    try:
        _release_host_lock(_scheduler_lock_path, "TaskIQ scheduler")
    finally:
        _scheduler_lock_acquired = False


def _try_acquire_worker_lock() -> bool:
    global _worker_lock_acquired
    if _try_acquire_host_lock(_worker_lock_path, "TaskIQ worker"):
        _worker_lock_acquired = True
        return True
    return False


def _release_worker_lock() -> None:
    global _worker_lock_acquired
    if not _worker_lock_acquired:
        return
    try:
        _release_host_lock(_worker_lock_path, "TaskIQ worker")
    finally:
        _worker_lock_acquired = False


def start_taskiq_worker(workers: Optional[int] = None) -> None:
    """Start an embedded TaskIQ async worker subprocess guarded by a host lock."""
    global _worker_thread, _worker_process

    if _worker_thread is not None and _worker_thread.is_alive():
        logger.warning("TaskIQ worker 已经在运行中")
        return

    if not _try_acquire_worker_lock():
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
        finally:
            _release_worker_lock()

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
            _release_worker_lock()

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

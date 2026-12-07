"""Optional Celery application setup and embedded worker/beat lifecycle helpers."""

from __future__ import annotations

import errno
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from typing import Optional
from urllib.parse import quote

try:
    from celery import Celery
    from kombu import Queue
except ImportError as exc:
    raise RuntimeError(
        'Celery 支持未安装，请先安装可选依赖: uv sync --extra celery 或 pip install ".[celery]"'
    ) from exc

from app.settings.config import settings
from app.tasks.celery_config import BEAT_SCHEDULE, TASK_MODULES, TASK_ROUTES
from app.utils.log_control import logger


def get_redis_url(db_number: Optional[int] = None) -> str:
    """Build a URL-escaped Redis connection URL for Celery broker/backend."""
    redis_host = settings.REDIS_HOST
    redis_port = settings.REDIS_PORT
    redis_password = settings.REDIS_PASSWORD
    redis_db = settings.REDIS_DB if db_number is None else db_number

    if redis_password:
        encoded_password = quote(redis_password, safe="")
        return f"redis://:{encoded_password}@{redis_host}:{redis_port}/{redis_db}"
    return f"redis://{redis_host}:{redis_port}/{redis_db}"


celery_app = Celery(
    "celery_app",
    broker=get_redis_url(),
    backend=get_redis_url(settings.celery_result_db),
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Disable broker connection pooling to avoid races between embedded workers and FastAPI handlers.
    broker_pool_limit=0,
    timezone="Asia/Shanghai",
    enable_utc=False,
    result_expires=3600,
    result_persistent=True,
    task_acks_late=True,
    worker_prefetch_multiplier=4,
    task_time_limit=3600,
    task_soft_time_limit=3000,
    task_queues=tuple(Queue(name) for name in settings.celery_queues),
    task_default_queue="default",
    task_default_exchange="tasks",
    task_default_routing_key="task.default",
    worker_max_tasks_per_child=1000,
    worker_disable_rate_limits=False,
    worker_hijack_root_logger=False,
    worker_log_format="[%(asctime)s: %(levelname)s/%(processName)s] %(message)s",
    worker_task_log_format="[%(asctime)s: %(levelname)s/%(processName)s] [%(task_name)s(%(task_id)s)] %(message)s",
    beat_schedule_filename="celery-beat-schedule",
)

celery_app.conf.update(task_routes=TASK_ROUTES, beat_schedule=BEAT_SCHEDULE)
celery_app.autodiscover_tasks(TASK_MODULES, related_name=None, force=True)

_worker_thread = None
_worker_process = None
_beat_thread = None
_beat_process = None
_beat_lock_acquired = False

_project_slug = settings.PROJECT_NAME.lower().replace(" ", "-")
_beat_lock_path = os.path.join(tempfile.gettempdir(), f"{_project_slug}_celery_beat.lock")
_beat_schedule_path = os.path.join(tempfile.gettempdir(), f"{_project_slug}-celery-beat-schedule")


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


def _read_beat_lock_owner() -> dict:
    """Read beat lock owner metadata while staying compatible with pid-only lock files."""
    try:
        with open(_beat_lock_path, "r", encoding="utf-8") as lock_file:
            raw_owner = lock_file.read().strip()
    except OSError:
        return {"pid": 0, "hostname": ""}

    if not raw_owner:
        return {"pid": 0, "hostname": ""}

    try:
        owner = json.loads(raw_owner)
        return {
            "pid": int(owner.get("pid") or 0),
            "hostname": str(owner.get("hostname") or ""),
        }
    except (json.JSONDecodeError, TypeError, ValueError):
        try:
            return {"pid": int(raw_owner), "hostname": ""}
        except ValueError:
            return {"pid": 0, "hostname": ""}


def _is_beat_lock_owner_alive(owner: dict) -> bool:
    owner_hostname = owner.get("hostname")
    if owner_hostname and owner_hostname != socket.gethostname():
        return False
    return _is_process_alive(int(owner.get("pid") or 0))


def _try_acquire_beat_lock() -> bool:
    """Acquire a project-scoped host lock so only one worker spawns Celery beat."""
    global _beat_lock_acquired

    while True:
        try:
            lock_fd = os.open(_beat_lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(lock_fd, "w", encoding="utf-8") as lock_file:
                lock_file.write(json.dumps({"pid": os.getpid(), "hostname": socket.gethostname()}))
            _beat_lock_acquired = True
            return True
        except FileExistsError:
            owner = _read_beat_lock_owner()
            if _is_beat_lock_owner_alive(owner):
                logger.info(f"Celery beat 已由进程 {owner['pid']} 启动，当前进程跳过启动")
                return False
            try:
                os.remove(_beat_lock_path)
                logger.warning(f"清理 Celery beat 过期锁文件: {_beat_lock_path}, owner={owner}")
            except FileNotFoundError:
                continue
            except OSError as exc:
                logger.warning(f"Celery beat 锁文件被占用，当前进程跳过启动: {exc}")
                return False


def _release_beat_lock() -> None:
    global _beat_lock_acquired
    if not _beat_lock_acquired:
        return
    try:
        os.remove(_beat_lock_path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning(f"释放 Celery beat 锁文件失败: {exc}")
    finally:
        _beat_lock_acquired = False


def start_celery_worker(concurrency: Optional[int] = None) -> None:
    """Start an embedded Celery worker subprocess (solo on Windows, prefork on Unix)."""
    global _worker_thread, _worker_process

    if _worker_thread is not None and _worker_thread.is_alive():
        logger.warning("Celery worker 已经在运行中")
        return

    if concurrency is None:
        concurrency = settings.CELERY_WORKER_CONCURRENCY

    def run_worker():
        global _worker_process
        try:
            logger.info("正在启动 Celery worker...")
            worker_hostname = f"celery_worker@{socket.gethostname()}-{os.getpid()}"
            worker_pool = "solo" if sys.platform == "win32" else "prefork"
            cmd = [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "app.celery.celery_app",
                "worker",
                "--loglevel=info",
                "--events",
                f"--pool={worker_pool}",
                f"--hostname={worker_hostname}",
                f'--queues={",".join(settings.celery_queues)}',
            ]
            if worker_pool != "solo":
                cmd.append(f"--concurrency={concurrency}")
            else:
                logger.info("当前为 Windows solo pool（单执行槽），并发数配置不生效")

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
            logger.info(
                f"Celery worker 启动成功 (pool={worker_pool}, concurrency={concurrency if worker_pool != 'solo' else 1})"
            )
            for line in _worker_process.stdout:
                if line.strip():
                    logger.info(f"[Celery Worker] {line.strip()}")
        except Exception as exc:
            logger.error(f"Celery worker 启动失败: {exc}")

    _worker_thread = threading.Thread(target=run_worker, daemon=True, name="CeleryWorkerThread")
    _worker_thread.start()


def stop_celery_worker(timeout: int = 30) -> None:
    """Stop the embedded Celery worker subprocess gracefully."""
    global _worker_thread, _worker_process

    try:
        if _worker_process is not None:
            logger.info("正在关闭 Celery worker...")
            _worker_process.terminate()
            try:
                _worker_process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning("Celery worker 关闭超时，强制终止")
                _worker_process.kill()
                _worker_process.wait()
            _worker_process = None

        if _worker_thread is not None and _worker_thread.is_alive():
            _worker_thread.join(timeout=5)
            _worker_thread = None
    except Exception as exc:
        logger.error(f"关闭 Celery worker 时出错: {exc}")


def start_celery_beat() -> None:
    """Start an embedded Celery beat scheduler guarded by a host lock."""
    global _beat_thread, _beat_process

    if _beat_thread is not None and _beat_thread.is_alive():
        logger.warning("Celery beat 已经在运行中")
        return

    if not _try_acquire_beat_lock():
        return

    def run_beat():
        global _beat_process
        try:
            logger.info("正在启动 Celery beat...")
            cmd = [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "app.celery.celery_app",
                "beat",
                "--loglevel=info",
                f"--schedule={_beat_schedule_path}",
            ]
            child_env = dict(os.environ, PYTHONIOENCODING="utf-8:replace")
            _beat_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=child_env,
                bufsize=1,
            )
            logger.info("Celery beat 启动成功")
            for line in _beat_process.stdout:
                if line.strip():
                    logger.info(f"[Celery Beat] {line.strip()}")
        except Exception as exc:
            logger.error(f"Celery beat 启动失败: {exc}")
        finally:
            _release_beat_lock()

    _beat_thread = threading.Thread(target=run_beat, daemon=True, name="CeleryBeatThread")
    _beat_thread.start()


def stop_celery_beat(timeout: int = 30) -> None:
    """Stop the embedded Celery beat subprocess gracefully."""
    global _beat_thread, _beat_process

    try:
        if _beat_process is not None:
            logger.info("正在关闭 Celery beat...")
            _beat_process.terminate()
            try:
                _beat_process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning("Celery beat 关闭超时，强制终止")
                _beat_process.kill()
                _beat_process.wait()
            _beat_process = None
            _release_beat_lock()

        if _beat_thread is not None and _beat_thread.is_alive():
            _beat_thread.join(timeout=5)
            _beat_thread = None
    except Exception as exc:
        logger.error(f"关闭 Celery beat 时出错: {exc}")

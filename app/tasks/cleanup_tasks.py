"""Periodic task for pruning expired temporary objects from MinIO."""

from datetime import datetime, timedelta, timezone

from app.celery.celery_app import celery_app
from app.settings import settings
from app.utils.celery_task_utils import run_async_task
from app.utils.log_control import logger
from app.utils.minio_utils import StorageBucket, get_storage


async def _cleanup_tmp_objects_async() -> int:
    """Scan the temporary bucket and remove objects older than TMP_RETAIN_HOURS."""
    if not settings.MINIO_ENABLED:
        logger.debug("MINIO_ENABLED=false，跳过 app-tmp 临时对象回收")
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.TMP_RETAIN_HOURS)
    storage = get_storage()
    removed = 0
    async for object_key in storage.list_objects(StorageBucket.TMP, prefix=""):
        stat = await storage.stat_object(StorageBucket.TMP, object_key)
        last_modified = stat.last_modified
        if last_modified < cutoff:
            await storage.remove_object(StorageBucket.TMP, object_key)
            removed += 1
            logger.info(f"app-tmp 回收: {object_key}（last_modified={last_modified.isoformat()}）")
    if removed:
        logger.info(f"app-tmp 回收完成，共删除 {removed} 个超期对象")
    return removed


@celery_app.task(name="app.tasks.cleanup_tasks.cleanup_tmp_objects")
def cleanup_tmp_objects() -> int:
    """Daily Celery beat task that cleans up expired objects in the tmp bucket."""
    return run_async_task(_cleanup_tmp_objects_async())

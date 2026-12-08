"""Periodic native-async TaskIQ task for pruning expired temporary objects from MinIO."""

from datetime import datetime, timedelta, timezone

from app.settings import settings
from app.taskiq.broker import broker
from app.utils.log_control import logger
from app.utils.minio_utils import StorageBucket, StorageError, StorageObjectNotFoundError, get_storage


async def _cleanup_tmp_objects_async() -> int:
    """Scan the temporary bucket and remove objects older than TMP_RETAIN_HOURS without N+1 stat RPCs."""
    if not settings.MINIO_ENABLED:
        logger.debug("MINIO_ENABLED=false，跳过 app-tmp 临时对象回收")
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.TMP_RETAIN_HOURS)
    storage = get_storage()
    try:
        await storage.ensure_buckets()
    except StorageError as exc:
        logger.warning(f"app-tmp 回收前检查存储桶失败，跳过本次回收: {exc}")
        return 0

    removed = 0
    errors = 0
    async for object_key, last_modified in storage.list_objects_with_meta(StorageBucket.TMP, prefix=""):
        try:
            if last_modified is None:
                stat = await storage.stat_object(StorageBucket.TMP, object_key)
                last_modified = stat.last_modified
            if last_modified.tzinfo is None:
                last_modified = last_modified.replace(tzinfo=timezone.utc)
            if last_modified < cutoff:
                await storage.remove_object(StorageBucket.TMP, object_key)
                removed += 1
                logger.info(f"app-tmp 回收: {object_key}（last_modified={last_modified.isoformat()}）")
        except StorageObjectNotFoundError:
            continue
        except Exception as exc:
            errors += 1
            logger.warning(f"app-tmp 回收单条对象失败（已跳过）: key={object_key}, error={exc}")

    if removed or errors:
        logger.info(f"app-tmp 回收完成，共删除 {removed} 个超期对象，跳过失败 {errors} 个")
    return removed


@broker.task(
    task_name="app.tasks.cleanup_tasks.cleanup_tmp_objects",
    schedule=[{"cron": "30 3 * * *", "cron_offset": "Asia/Shanghai"}],
)
async def cleanup_tmp_objects() -> int:
    """Daily TaskIQ scheduled task that cleans up expired objects in the tmp bucket."""
    return await _cleanup_tmp_objects_async()

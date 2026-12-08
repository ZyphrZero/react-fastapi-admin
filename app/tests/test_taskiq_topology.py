import asyncio
import importlib
from unittest.mock import patch

import pytest

from app.settings.config import Settings


class TestTaskiqSettings:
    def test_taskiq_result_db_never_overflows_db_15(self) -> None:
        cfg_default = Settings(_env_file=None, REDIS_DB=0)
        cfg_max = Settings(_env_file=None, REDIS_DB=15)
        cfg_explicit = Settings(_env_file=None, REDIS_DB=15, TASKIQ_RESULT_DB=14)

        assert cfg_default.taskiq_result_db == 1
        assert cfg_max.taskiq_result_db == 15
        assert cfg_explicit.taskiq_result_db == 14

    def test_queue_name_falls_back_to_default(self) -> None:
        cfg_blank = Settings(_env_file=None, TASKIQ_QUEUE_NAME="   ")
        cfg_custom = Settings(_env_file=None, TASKIQ_QUEUE_NAME="jobs")

        assert cfg_blank.taskiq_queue_name == "default"
        assert cfg_custom.taskiq_queue_name == "jobs"


class TestTaskiqTopology:
    def test_broker_queue_matches_settings(self) -> None:
        pytest.importorskip("taskiq")
        pytest.importorskip("taskiq_redis")
        from app.settings import settings
        from app.taskiq.broker import broker

        assert broker.queue_name == settings.taskiq_queue_name

    def test_cleanup_task_registered_scheduled_and_skips_when_minio_disabled(self) -> None:
        pytest.importorskip("taskiq")
        pytest.importorskip("taskiq_redis")
        from app.taskiq.broker import broker, scheduler
        from app.tasks import cleanup_tasks

        task_name = "app.tasks.cleanup_tasks.cleanup_tmp_objects"
        assert task_name in broker.get_all_tasks()

        async def _load_schedules():
            source = scheduler.sources[0]
            await source.startup()
            return await source.get_schedules()

        schedules = asyncio.run(_load_schedules())
        matched = [item for item in schedules if item.task_name == task_name]
        assert len(matched) == 1
        assert matched[0].cron == "30 3 * * *"
        assert matched[0].cron_offset == "Asia/Shanghai"

        with patch.object(cleanup_tasks.settings, "MINIO_ENABLED", False):
            assert asyncio.run(cleanup_tasks._cleanup_tmp_objects_async()) == 0

    def test_scheduler_lock_name_includes_project_prefix(self) -> None:
        pytest.importorskip("taskiq")
        pytest.importorskip("taskiq_redis")
        from app.settings import settings

        broker_module = importlib.import_module("app.taskiq.broker")
        prefix = settings.PROJECT_NAME.lower().replace(" ", "-")
        assert broker_module._scheduler_lock_path.endswith("taskiq_scheduler.lock")
        assert prefix in broker_module._scheduler_lock_path.replace("\\", "/").split("/")[-1]

    def test_get_redis_url_escapes_special_password_characters(self) -> None:
        pytest.importorskip("taskiq")
        pytest.importorskip("taskiq_redis")
        broker_module = importlib.import_module("app.taskiq.broker")

        with patch.object(broker_module.settings, "REDIS_PASSWORD", "p@ss:w/rd#1"):
            url = broker_module.get_redis_url(db_number=2)
        assert "p%40ss%3Aw%2Frd%231@" in url
        assert url.endswith("/2")

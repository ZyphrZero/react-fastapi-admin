import asyncio
import importlib
from unittest.mock import patch

import pytest

from app.settings.config import Settings


class TestCelerySettings:
    def test_celery_result_db_never_overflows_db_15(self) -> None:
        cfg_default = Settings(_env_file=None, REDIS_DB=0)
        cfg_max = Settings(_env_file=None, REDIS_DB=15)
        cfg_explicit = Settings(_env_file=None, REDIS_DB=15, CELERY_RESULT_DB=14)

        assert cfg_default.celery_result_db == 1
        assert cfg_max.celery_result_db == 15
        assert cfg_explicit.celery_result_db == 14


class TestQueueTopology:
    def test_default_queue_only(self) -> None:
        pytest.importorskip("celery")
        from app.celery.celery_app import celery_app

        queue_names = {q.name for q in celery_app.conf.task_queues}
        assert queue_names == {"default"}

    def test_queues_follow_settings(self) -> None:
        from app.settings import settings

        assert settings.celery_queues == ["default"]
        assert settings.celery_queues[0] == "default"

    def test_cleanup_task_registered_and_skips_when_minio_disabled(self) -> None:
        pytest.importorskip("celery")
        from app.celery.celery_app import celery_app
        from app.tasks import cleanup_tasks

        assert celery_app.conf.task_routes == {"app.tasks.cleanup_tasks.*": {"queue": "default"}}
        schedule_tasks = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}
        assert "app.tasks.cleanup_tasks.cleanup_tmp_objects" in schedule_tasks
        assert "app.tasks.cleanup_tasks.cleanup_tmp_objects" in celery_app.tasks

        with patch.object(cleanup_tasks.settings, "MINIO_ENABLED", False):
            assert asyncio.run(cleanup_tasks._cleanup_tmp_objects_async()) == 0

    def test_beat_lock_names_include_project_prefix(self) -> None:
        pytest.importorskip("celery")
        from app.settings import settings

        celery_module = importlib.import_module("app.celery.celery_app")
        prefix = settings.PROJECT_NAME.lower().replace(" ", "-")
        assert celery_module._beat_lock_path.endswith("celery_beat.lock")
        assert prefix in celery_module._beat_lock_path.replace("\\", "/").split("/")[-1]
        assert prefix in celery_module._beat_schedule_path.replace("\\", "/").split("/")[-1]

    def test_get_redis_url_escapes_special_password_characters(self) -> None:
        pytest.importorskip("celery")
        celery_module = importlib.import_module("app.celery.celery_app")

        with patch.object(celery_module.settings, "REDIS_PASSWORD", "p@ss:w/rd#1"):
            url = celery_module.get_redis_url(db_number=2)
        assert "p%40ss%3Aw%2Frd%231@" in url
        assert url.endswith("/2")

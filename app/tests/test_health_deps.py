import asyncio
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.application import create_app
from app.services import health_service


async def _ok() -> bool:
    return True


async def _bad() -> bool:
    return False


def _patch_probes(db=_ok, redis=None, minio=None):
    stack = ExitStack()
    stack.enter_context(patch.object(health_service, "check_db", new=db))
    stack.enter_context(patch.object(health_service, "check_redis", new=redis or _ok))
    stack.enter_context(patch.object(health_service, "check_minio", new=minio or _ok))
    stack.enter_context(patch.object(health_service.settings, "REDIS_ENABLED", True))
    stack.enter_context(patch.object(health_service.settings, "MINIO_ENABLED", True))
    return stack


class TestHealthDeps:
    def test_all_ok_returns_200(self) -> None:
        with _patch_probes():
            response = TestClient(create_app()).get("/health/deps")
        assert response.status_code == 200
        assert response.json()["data"] == {"db": "ok", "redis": "ok", "minio": "ok"}

    def test_any_failure_returns_503(self) -> None:
        with _patch_probes(redis=_bad):
            response = TestClient(create_app()).get("/health/deps")
        assert response.status_code == 503
        assert response.json()["data"]["redis"] == "err"

    def test_disabled_report_skip(self) -> None:
        with _patch_probes() as stack:
            redis_probe = stack.enter_context(patch.object(health_service, "check_redis"))
            stack.enter_context(patch.object(health_service.settings, "REDIS_ENABLED", False))
            stack.enter_context(patch.object(health_service.settings, "MINIO_ENABLED", False))
            deps = asyncio.run(health_service.collect_deps_health())
        redis_probe.assert_not_called()
        assert deps == {"db": "ok", "redis": "skip", "minio": "skip"}

        with _patch_probes() as stack:
            stack.enter_context(patch.object(health_service.settings, "REDIS_ENABLED", False))
            stack.enter_context(patch.object(health_service.settings, "MINIO_ENABLED", False))
            response = TestClient(create_app()).get("/health/deps")
        assert response.status_code == 200
        assert response.json()["data"] == {"db": "ok", "redis": "skip", "minio": "skip"}

    def test_check_minio_treats_zero_buckets_as_healthy(self) -> None:
        fake_client = MagicMock()
        fake_client._client.list_buckets.return_value = []
        with patch.object(health_service, "get_minio_client", return_value=fake_client):
            assert asyncio.run(health_service.check_minio()) is True

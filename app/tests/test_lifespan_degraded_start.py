import pytest
from fastapi import FastAPI

import app.application as application_module
import app.services.system_setting_service as system_setting_service_module
from app.application import lifespan
from app.settings import settings
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario
from app.utils.minio_utils import StorageUnavailableError


async def _noop_runtime_settings(*, app=None) -> None:
    return None


class _FakeUnreachableStorage:
    @staticmethod
    async def ensure_buckets() -> None:
        raise StorageUnavailableError("connection refused (test)")


class TestLifespanDegradedStart:
    def test_lifespan_starts_when_minio_unreachable(self, monkeypatch) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            monkeypatch.setattr(application_module, "get_storage", lambda: _FakeUnreachableStorage())
            monkeypatch.setattr(system_setting_service_module, "initialize_runtime_settings", _noop_runtime_settings)
            monkeypatch.setattr(settings, "TASKIQ_AUTOSTART", False)
            monkeypatch.setattr(settings, "MINIO_ENABLED", True)

            app = FastAPI()
            async with lifespan(app):
                assert app.state.db_runtime is not None

        run_db_scenario(scenario())

    def test_minio_disabled_skips_connection_even_with_invalid_endpoint(self, monkeypatch) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            monkeypatch.setattr(
                application_module, "get_storage", lambda: pytest.fail("MINIO_ENABLED=false 不应触碰存储")
            )
            monkeypatch.setattr(system_setting_service_module, "initialize_runtime_settings", _noop_runtime_settings)
            monkeypatch.setattr(settings, "TASKIQ_AUTOSTART", False)
            monkeypatch.setattr(settings, "MINIO_ENABLED", False)
            monkeypatch.setattr(settings, "MINIO_ENDPOINT", "http://invalid-scheme:9000")

            app = FastAPI()
            async with lifespan(app):
                assert app.state.db_runtime is not None

        run_db_scenario(scenario())

    def test_lifespan_propagates_non_storage_errors(self, monkeypatch) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            async def _boom_runtime_settings(*, app=None) -> None:
                raise RuntimeError("runtime settings broken (test)")

            monkeypatch.setattr(system_setting_service_module, "initialize_runtime_settings", _boom_runtime_settings)
            monkeypatch.setattr(settings, "TASKIQ_AUTOSTART", False)

            app = FastAPI()
            with pytest.raises(RuntimeError, match="runtime settings broken"):
                async with lifespan(app):
                    pass

        run_db_scenario(scenario())

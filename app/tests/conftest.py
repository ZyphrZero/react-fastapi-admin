import asyncio
import sys

import pytest

from app.settings import settings


def pytest_collection_modifyitems(config, items):
    """Restore Windows Proactor event loop policy after aerich import flips it to Selector."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


@pytest.fixture(autouse=True)
def _isolate_external_services(monkeypatch):
    """Keep unit tests isolated from external Redis/MinIO/TaskIQ services by default."""
    for flag in ("REDIS_ENABLED", "MINIO_ENABLED", "TASKIQ_AUTOSTART"):
        if hasattr(settings, flag):
            monkeypatch.setattr(settings, flag, False)

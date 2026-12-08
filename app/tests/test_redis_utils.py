import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.utils import redis_utils
from app.utils.redis_utils import CustomRedisClient, close_common_redis_client, get_common_redis_client


class TestRedisUtilsFixes:
    def test_prefix_key_does_not_duplicate_colon(self) -> None:
        client_with_colon = CustomRedisClient({"prefix": "rbac:"})
        client_without_colon = CustomRedisClient({"prefix": "rbac"})
        client_empty = CustomRedisClient({"prefix": ""})

        assert client_with_colon._get_key("auth:user:v1:1") == "rbac:auth:user:v1:1"
        assert client_without_colon._get_key("auth:user:v1:1") == "rbac:auth:user:v1:1"
        assert client_empty._get_key("auth:user:v1:1") == "auth:user:v1:1"

    def test_connect_failure_closes_client_and_leaves_state_clean(self) -> None:
        fake_raw = SimpleNamespace(
            ping=AsyncMock(side_effect=ConnectionError("refused")),
            aclose=AsyncMock(),
        )
        fake_module = SimpleNamespace(Redis=lambda **kwargs: fake_raw)
        client = CustomRedisClient({"host": "127.0.0.1", "port": 6379})

        with patch.object(redis_utils, "_import_aioredis", return_value=fake_module):
            with pytest.raises(ConnectionError):
                asyncio.run(client.connect())

        fake_raw.aclose.assert_awaited_once()
        assert client._redis is None

    def test_hset_mapping_uses_hset_not_deprecated_hmset(self) -> None:
        fake_raw = SimpleNamespace(hset=AsyncMock(return_value=2))
        client = CustomRedisClient({"prefix": "rbac:"})
        client._redis = fake_raw

        count = asyncio.run(client.hset("profile", mapping={"a": 1, "b": "x"}))

        assert count == 2
        fake_raw.hset.assert_awaited_once_with("rbac:profile", mapping={"a": "1", "b": "x"})

    def test_get_common_redis_client_reads_settings_lazily(self) -> None:
        redis_utils._common_redis_client = None
        try:
            with patch.object(redis_utils.settings, "REDIS_HOST", "redis.internal"):
                client = get_common_redis_client()
            assert client.host == "redis.internal"
        finally:
            redis_utils._common_redis_client = None

    def test_close_common_redis_client_closes_and_resets_global_singleton(self) -> None:
        close_mock = AsyncMock()
        dummy = SimpleNamespace(close=close_mock)
        redis_utils._common_redis_client = dummy
        try:
            asyncio.run(close_common_redis_client())
            close_mock.assert_awaited_once()
            assert redis_utils._common_redis_client is None
        finally:
            redis_utils._common_redis_client = None

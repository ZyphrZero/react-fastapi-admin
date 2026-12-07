import asyncio
from contextlib import asynccontextmanager
from unittest.mock import MagicMock, patch

from app.core.transactions import managed_transaction
from app.settings import settings


class TestTransactionConnectionBinding:
    def test_transactional_binds_default_connection(self) -> None:
        captured = {}

        @asynccontextmanager
        async def fake_in_transaction(**kwargs):
            captured.update(kwargs)
            yield

        tortoise_stub = MagicMock()
        tortoise_stub._inited = True

        with (
            patch("app.core.transactions.in_transaction", side_effect=lambda **kw: fake_in_transaction(**kw)),
            patch("app.core.transactions.Tortoise", tortoise_stub),
        ):

            async def run() -> None:
                async with managed_transaction():
                    pass

            asyncio.run(run())

        assert captured.get("connection_name") == settings.DB_CONNECTION

    def test_transactional_noop_without_tortoise(self) -> None:
        tortoise_stub = MagicMock()
        tortoise_stub._inited = False

        with (
            patch("app.core.transactions.in_transaction") as in_tx_mock,
            patch("app.core.transactions.Tortoise", tortoise_stub),
        ):

            async def run() -> None:
                async with managed_transaction():
                    pass

            asyncio.run(run())

        in_tx_mock.assert_not_called()

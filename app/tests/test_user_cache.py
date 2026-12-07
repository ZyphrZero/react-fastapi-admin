import asyncio
from contextlib import ExitStack
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.core import user_cache
from app.models.admin import User
from app.schemas.users import ProfileUpdate
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario
from app.utils.password import get_password_hash, verify_password


class _FakeRedis:
    """In-memory Redis double capturing values and TTLs."""

    def __init__(self):
        self.store = {}
        self.ttls = {}
        self.get_calls = 0
        self.set_calls = 0

    async def get(self, key, default=None, deserialize=True):
        self.get_calls += 1
        return self.store.get(key, default)

    async def set(self, key, value, expire=None, serialize=True):
        self.set_calls += 1
        self.store[key] = value
        self.ttls[key] = expire
        return True

    async def delete(self, *keys):
        removed = 0
        for key in keys:
            if self.store.pop(key, None) is not None:
                removed += 1
        return removed


def _fake_user(**overrides) -> User:
    values = dict(
        id=7,
        username="alice",
        nickname="Alice",
        avatar=None,
        email="a@x.com",
        phone=None,
        password="hashed-secret",
        is_active=True,
        is_superuser=False,
        last_login=datetime(2026, 10, 19, 21, 0, 0),
        session_version=3,
        refresh_token_jti="jti-x",
        created_at=datetime(2026, 10, 1, 8, 0, 0),
        updated_at=datetime(2026, 10, 1, 8, 0, 0),
    )
    values.update(overrides)
    return User._init_from_db(**values)


def _enabled(fake: _FakeRedis, ttl: int = 600):
    stack = ExitStack()
    stack.enter_context(patch.object(user_cache.settings, "REDIS_ENABLED", True))
    stack.enter_context(patch.object(user_cache.settings, "AUTH_USER_CACHE_TTL", ttl))
    stack.enter_context(patch.object(user_cache, "get_common_redis_client", lambda: fake))
    return stack


class TestUserCacheRoundtrip:
    def test_roundtrip_rehydrates_user_without_password(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            fake = _FakeRedis()
            with _enabled(fake):
                await user_cache.cache_user(_fake_user())
                cached = await user_cache.get_cached_user(7)
            assert cached is not None
            assert cached.username == "alice"
            assert cached.session_version == 3
            assert cached.is_active is True
            assert isinstance(cached.last_login, datetime)
            assert cached.password is None

        run_db_scenario(scenario())

    def test_field_names_resolve_without_tortoise_init(self) -> None:
        async def scenario():
            from tortoise import Tortoise

            if Tortoise._inited:
                await Tortoise.close_connections()
                Tortoise._inited = False
            user_cache._field_names_cache = None

            fake = _FakeRedis()
            with _enabled(fake):
                await user_cache.cache_user(_fake_user())
            payload = fake.store.get("auth:user:v1:7")
            assert payload is not None
            for required in ("id", "username", "is_active", "is_superuser", "session_version"):
                assert required in payload

        run_db_scenario(scenario())

    def test_cache_write_passes_configured_ttl(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            fake = _FakeRedis()
            with _enabled(fake, ttl=450):
                await user_cache.cache_user(_fake_user())
            assert fake.set_calls == 1
            assert fake.ttls["auth:user:v1:7"] == 450

        run_db_scenario(scenario())


class TestLoadAuthedUser:
    def test_second_load_hits_cache_not_db(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            fake = _FakeRedis()
            repo_get = AsyncMock(side_effect=lambda uid: _fake_user(id=uid))
            with _enabled(fake), patch.object(user_cache.user_repository, "get", new=repo_get):
                first = await user_cache.load_authed_user(7)
                second = await user_cache.load_authed_user(7)
            assert first is not None and second is not None
            assert repo_get.await_count == 1

        run_db_scenario(scenario())

    def test_disabled_skips_cache_entirely(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            fake = _FakeRedis()
            repo_get = AsyncMock(side_effect=lambda uid: _fake_user(id=uid))
            with (
                patch.object(user_cache.settings, "REDIS_ENABLED", False),
                patch.object(user_cache, "get_common_redis_client", lambda: fake),
                patch.object(user_cache.user_repository, "get", new=repo_get),
            ):
                await user_cache.load_authed_user(7)
                await user_cache.load_authed_user(7)
            assert repo_get.await_count == 2
            assert fake.get_calls == 0

        run_db_scenario(scenario())

    def test_redis_error_falls_back_to_db(self) -> None:
        class _BrokenRedis(_FakeRedis):
            async def get(self, key, default=None, deserialize=True):
                raise ConnectionError("redis down (test)")

        async def scenario():
            await init_sqlite_memory_for_transactions()
            broken = _BrokenRedis()
            repo_get = AsyncMock(side_effect=lambda uid: _fake_user(id=uid))
            with _enabled(broken), patch.object(user_cache.user_repository, "get", new=repo_get):
                user = await user_cache.load_authed_user(7)
            assert user is not None
            assert repo_get.await_count == 1

        run_db_scenario(scenario())

    def test_invalidate_forces_next_load_from_db(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            fake = _FakeRedis()
            repo_get = AsyncMock(side_effect=lambda uid: _fake_user(id=uid))
            with _enabled(fake), patch.object(user_cache.user_repository, "get", new=repo_get):
                await user_cache.load_authed_user(7)
                await user_cache.invalidate_user_cache(7)
                await user_cache.load_authed_user(7)
            assert repo_get.await_count == 2

        run_db_scenario(scenario())


class TestInvalidationAndSafety:
    def test_update_profile_with_cached_user_preserves_db_password(self) -> None:
        """Updating profile via a cached user (password=None) must never wipe the persisted password."""
        from app.services import auth_service

        async def scenario():
            await init_sqlite_memory_for_transactions()
            created = await User.create(
                username="bob",
                nickname="Bob",
                email="bob@example.com",
                password=get_password_hash("Admin@123"),
                is_active=True,
            )
            fake = _FakeRedis()
            with _enabled(fake):
                await user_cache.load_authed_user(created.id)
                cached = await user_cache.load_authed_user(created.id)
                assert cached is not None and cached.password is None

                await auth_service.update_current_user_profile(cached, ProfileUpdate(nickname="BobUpdated"))
                assert f"auth:user:v1:{created.id}" not in fake.store

            reloaded = await User.get(id=created.id)
            assert reloaded.nickname == "BobUpdated"
            assert reloaded.password is not None
            assert verify_password("Admin@123", reloaded.password) is True

        run_db_scenario(scenario())

    def test_logout_invalidates_cache(self) -> None:
        from app.services import auth_service

        user = SimpleNamespace(id=7, session_version=2, refresh_token_jti="j", save=AsyncMock())
        with patch("app.services.auth_service.invalidate_user_cache", new=AsyncMock()) as invalidate:
            asyncio.run(auth_service.logout(user))
        invalidate.assert_awaited_once_with(7)
        user.save.assert_awaited_once()

    def test_update_user_invalidates_cache(self) -> None:
        from app.schemas.users import UserUpdate
        from app.services import user_admin_service

        existing = SimpleNamespace(id=7, is_superuser=False, is_active=True)
        with (
            patch("app.services.user_admin_service.user_repository.get", new=AsyncMock(return_value=existing)),
            patch("app.services.user_admin_service.user_repository.get_by_email", new=AsyncMock(return_value=None)),
            patch("app.services.user_admin_service.user_repository.get_by_username", new=AsyncMock(return_value=None)),
            patch("app.services.user_admin_service.user_repository.update", new=AsyncMock(return_value=existing)),
            patch(
                "app.services.user_admin_service.admin_permission_service.ensure_can_update_user",
                new=AsyncMock(),
            ),
            patch(
                "app.services.user_admin_service.invalidate_user_cache",
                new=AsyncMock(),
            ) as invalidate,
        ):
            asyncio.run(
                user_admin_service.update_user(
                    UserUpdate(id=7, nickname="新昵称"), actor=SimpleNamespace(id=1, is_superuser=True)
                )
            )
        invalidate.assert_awaited_once_with(7)

import json
import unittest
from types import SimpleNamespace

from fastapi.responses import Response
from starlette.requests import Request

from app.api.v1.base.base import get_app_meta, register_user
from app.api.v1.system_settings.system_settings import ensure_superuser
from app.core.bootstrap import init_roles
from app.core.exceptions import AuthorizationError, ValidationError
from app.models.admin import User
from app.schemas.login import CredentialsSchema, RegisterSchema
from app.schemas.system_settings import SecuritySettingsUpdate
from app.services.auth_service import auth_service
from app.services.system_setting_service import system_setting_service
from app.settings import settings
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario


def make_register_request(client_ip: str = "127.0.0.1") -> Request:
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/base/register",
        "query_string": b"",
        "headers": [],
        "client": (client_ip, 12345),
    }
    return Request(scope, receive)


class RegistrationFlowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._original_registration_enabled = settings.REGISTRATION_ENABLED

    def tearDown(self) -> None:
        settings.REGISTRATION_ENABLED = self._original_registration_enabled

    def test_app_meta_exposes_registration_flag_and_password_policy(self) -> None:
        async def scenario():
            settings.REGISTRATION_ENABLED = False
            disabled_resp = await get_app_meta()
            disabled_body = json.loads(disabled_resp.body)
            self.assertFalse(disabled_body["data"]["registration_enabled"])
            self.assertIn("password_min_length", disabled_body["data"]["password_policy"])

            settings.REGISTRATION_ENABLED = True
            enabled_resp = await get_app_meta()
            enabled_body = json.loads(enabled_resp.body)
            self.assertTrue(enabled_body["data"]["registration_enabled"])

        run_db_scenario(scenario())

    def test_registration_toggle_and_full_account_lifecycle(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()
            await init_roles()

            # Registration is closed by default.
            settings.REGISTRATION_ENABLED = False
            with self.assertRaisesRegex(AuthorizationError, "已关闭注册通道"):
                await register_user(
                    RegisterSchema(username="alice", password="Password1!", nickname="Alice"),
                    make_register_request(),
                    Response(),
                )

            # Non-superuser cannot manage system settings.
            with self.assertRaisesRegex(AuthorizationError, "只有超级管理员才能访问系统设置"):
                ensure_superuser(SimpleNamespace(is_superuser=False))

            # Superadmin enables registration via security settings.
            updated = await system_setting_service.update_security_settings(
                SecuritySettingsUpdate(registration_enabled=True)
            )
            self.assertTrue(updated["registration_enabled"])
            self.assertTrue(settings.REGISTRATION_ENABLED)

            # Registration succeeds, sets HttpOnly refresh cookie, omits refresh_token from JSON.
            response = Response()
            register_resp = await register_user(
                RegisterSchema(username="alice.dev", password="Password1!", nickname="Alice"),
                make_register_request(),
                response,
            )
            body = json.loads(register_resp.body)
            self.assertEqual(body["code"], 200)
            self.assertEqual(body["msg"], "注册成功")
            self.assertEqual(body["data"]["username"], "alice.dev")
            self.assertIn("access_token", body["data"])
            self.assertNotIn("refresh_token", body["data"])
            self.assertIn("HttpOnly", response.headers.get("set-cookie", ""))

            created_user = await User.filter(username="alice.dev").prefetch_related("roles").first()
            self.assertIsNotNone(created_user)
            self.assertEqual(created_user.nickname, "Alice")
            self.assertIsNone(created_user.email)
            self.assertTrue(created_user.is_active)
            self.assertFalse(created_user.is_superuser)
            self.assertEqual([role.name for role in created_user.roles], ["普通用户"])

            # Registered user gets normal user menu only and can log in normally.
            user_menu = await auth_service.get_current_user_menu(created_user)
            self.assertEqual([item["path"] for item in user_menu], ["/dashboard"])
            login_payload = await auth_service.login(
                CredentialsSchema(username="alice.dev", password="Password1!")
            )
            self.assertIn("access_token", login_payload)

            # Blank nickname falls back to username.
            await auth_service.register(
                RegisterSchema(username="bob_01", password="Password1!", nickname="   ")
            )
            bob = await User.filter(username="bob_01").first()
            self.assertIsNotNone(bob)
            self.assertEqual(bob.nickname, "bob_01")

            # Duplicate username is rejected.
            with self.assertRaisesRegex(ValidationError, "该用户名已被使用"):
                await auth_service.register(
                    RegisterSchema(username="alice.dev", password="Password1!")
                )

            # Invalid username format is rejected.
            for bad_username in ("ab", "_bad", "bad name", "a" * 21):
                with self.assertRaisesRegex(ValidationError, "用户名需为"):
                    await auth_service.register(
                        RegisterSchema(username=bad_username, password="Password1!")
                    )

            # Weak password is rejected against active password policy.
            with self.assertRaisesRegex(ValidationError, "密码强度不足"):
                await auth_service.register(
                    RegisterSchema(username="charlie", password="weak")
                )

            # Turning registration off blocks new signups immediately.
            await system_setting_service.update_security_settings(
                SecuritySettingsUpdate(registration_enabled=False)
            )
            self.assertFalse(settings.REGISTRATION_ENABLED)
            with self.assertRaisesRegex(AuthorizationError, "已关闭注册通道"):
                await auth_service.register(
                    RegisterSchema(username="david", password="Password1!")
                )

        run_db_scenario(scenario())


if __name__ == "__main__":
    unittest.main()

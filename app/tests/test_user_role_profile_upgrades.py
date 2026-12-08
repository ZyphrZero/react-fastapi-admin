import unittest

from app.core.navigation import ASSIGNABLE_MENU_PATHS
from app.models.admin import USER_PUBLIC_ID_ALPHABET, USER_PUBLIC_ID_LENGTH, Api, AuditLog, Role, User
from app.schemas.users import UserCreate
from app.services.auth_service import auth_service
from app.services.role_admin_service import role_admin_service
from app.services.user_admin_service import user_admin_service
from app.tests.modules.db_helpers import init_sqlite_memory_for_transactions, run_db_scenario
from app.utils.password import get_password_hash


class UserRoleAndProfileUpgradesTestCase(unittest.TestCase):
    def test_user_list_filters_id_lookup_optional_email_and_detail_roles(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            admin_role = await Role.create(
                name="管理员",
                desc="系统内置管理员角色",
                menu_paths=["/dashboard", "/system/users"],
                api_ids=[],
            )
            default_role = await Role.create(
                name="普通用户",
                desc="默认注册角色",
                menu_paths=["/dashboard"],
                api_ids=[],
            )
            auditor_role = await Role.create(
                name="审计观察员",
                desc="负责查看操作审计日志",
                menu_paths=["/dashboard", "/system/audit"],
                api_ids=[],
            )

            superuser = await User.create(
                username="root_admin",
                nickname="超级管理员",
                email="root@example.com",
                phone="13800138000",
                password=get_password_hash("Admin@123456"),
                is_active=True,
                is_superuser=True,
            )
            await superuser.roles.add(admin_role, auditor_role)

            # Create user via UserAdminService without email (optional email) and no explicit roles.
            await user_admin_service.create_user(
                UserCreate(
                    username="ops_member",
                    nickname="运维成员",
                    email=None,
                    phone="13912345678",
                    password="User@123456",
                    is_active=True,
                    is_superuser=False,
                    role_ids=[],
                ),
                actor=superuser,
            )
            ops_user = await User.get(username="ops_member")
            self.assertIsNone(ops_user.email)

            disabled_user = await User.create(
                username="suspended_acc",
                nickname="停用账号",
                email="suspended@example.com",
                password=get_password_hash("User@123456"),
                is_active=False,
                is_superuser=False,
            )
            await disabled_user.roles.add(default_role, auditor_role)

            # Verify get_user_detail includes both admin id, 10-char public uid, and assigned roles.
            ops_detail = await user_admin_service.get_user_detail(ops_user.id)
            self.assertEqual(ops_detail["id"], ops_user.id)
            self.assertEqual(ops_detail["uuid"], ops_user.uuid)
            self.assertEqual(len(ops_user.uuid), USER_PUBLIC_ID_LENGTH)
            self.assertTrue(all(ch in USER_PUBLIC_ID_ALPHABET for ch in ops_user.uuid))
            self.assertEqual([item["name"] for item in ops_detail["roles"]], ["普通用户"])
            self.assertNotIn("password", ops_detail)
            self.assertNotIn("session_version", ops_detail)
            self.assertNotIn("refresh_token_jti", ops_detail)

            # Verify short UID keyword search in UserManagement.
            by_uuid = await user_admin_service.list_users(
                page=1,
                page_size=20,
                keyword=ops_user.uuid[:6],
            )
            self.assertEqual(by_uuid["total"], 1)
            self.assertEqual(by_uuid["data"][0]["uuid"], ops_user.uuid)

            # Verify #ID keyword search and summary counts.
            by_hash_id = await user_admin_service.list_users(
                page=1,
                page_size=20,
                keyword=f"#{ops_user.id}",
            )
            self.assertEqual(by_hash_id["total"], 1)
            self.assertEqual(by_hash_id["data"][0]["id"], ops_user.id)
            self.assertEqual(
                by_hash_id["summary"],
                {
                    "total_users": 3,
                    "active_count": 2,
                    "inactive_count": 1,
                    "superuser_count": 1,
                },
            )

            # Verify phone search via keyword.
            by_phone = await user_admin_service.list_users(
                page=1,
                page_size=20,
                keyword="1391234",
            )
            self.assertEqual([item["username"] for item in by_phone["data"]], ["ops_member"])

            # Verify filtering by status, superuser, and role_id.
            inactive_only = await user_admin_service.list_users(
                page=1,
                page_size=20,
                is_active=False,
            )
            self.assertEqual([item["id"] for item in inactive_only["data"]], [disabled_user.id])

            by_auditor_role = await user_admin_service.list_users(
                page=1,
                page_size=20,
                role_id=auditor_role.id,
            )
            self.assertEqual(by_auditor_role["total"], 2)
            self.assertEqual(
                {item["id"] for item in by_auditor_role["data"]},
                {superuser.id, disabled_user.id},
            )

        run_db_scenario(scenario())

    def test_role_list_id_desc_search_builtin_flag_and_summary(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            builtin_admin = await Role.create(
                name="管理员",
                desc="内置管理员",
                menu_paths=["/dashboard"],
                api_ids=[],
            )
            builtin_normal = await Role.create(
                name="普通用户",
                desc="内置普通角色",
                menu_paths=["/dashboard"],
                api_ids=[],
            )
            custom_role = await Role.create(
                name="财务专员",
                desc="负责账单核对与报表导出",
                menu_paths=["/dashboard"],
                api_ids=[],
            )

            u1 = await User.create(
                username="fin_u1",
                password=get_password_hash("User@123456"),
                is_active=True,
                is_superuser=False,
            )
            await u1.roles.add(builtin_normal, custom_role)

            all_res = await role_admin_service.list_roles(page=1, page_size=20)
            self.assertEqual(all_res["total"], 3)
            self.assertEqual(
                all_res["summary"],
                {
                    "total_roles": 3,
                    "builtin_count": 2,
                    "custom_count": 1,
                    "assigned_users_total": 1,
                },
            )
            by_id_map = {item["id"]: item for item in all_res["data"]}
            self.assertTrue(by_id_map[builtin_admin.id]["is_builtin"])
            self.assertTrue(by_id_map[builtin_normal.id]["is_builtin"])
            self.assertFalse(by_id_map[custom_role.id]["is_builtin"])

            # Search role by #ID and verify summary remains global.
            id_search = await role_admin_service.list_roles(
                page=1,
                page_size=20,
                role_name=f"#{custom_role.id}",
            )
            self.assertEqual([item["id"] for item in id_search["data"]], [custom_role.id])
            self.assertEqual(id_search["summary"]["assigned_users_total"], 1)

            # Search role by description keyword.
            desc_search = await role_admin_service.list_roles(
                page=1,
                page_size=20,
                role_name="账单核对",
            )
            self.assertEqual([item["name"] for item in desc_search["data"]], ["财务专员"])

        run_db_scenario(scenario())

    def test_profile_overview_for_superuser_and_normal_user(self) -> None:
        async def scenario():
            await init_sqlite_memory_for_transactions()

            api_a = await Api.create(
                path="/api/v1/user/list",
                method="GET",
                summary="查看用户列表",
                tags="用户管理",
            )
            api_b = await Api.create(
                path="/api/v1/role/list",
                method="GET",
                summary="查看角色列表",
                tags="角色管理",
            )
            member_role = await Role.create(
                name="用户运营",
                desc="可查看用户列表",
                menu_paths=["/dashboard", "/system/users"],
                api_ids=[api_a.id],
            )

            normal_user = await User.create(
                username="operator_a",
                nickname="运营小王",
                email="operator@example.com",
                password=get_password_hash("User@123456"),
                is_active=True,
                is_superuser=False,
            )
            await normal_user.roles.add(member_role)

            super_user = await User.create(
                username="super_boss",
                nickname="总管理员",
                password=get_password_hash("Admin@123456"),
                is_active=True,
                is_superuser=True,
            )

            await AuditLog.create(
                request_id="req-normal-001",
                user_id=normal_user.id,
                username=normal_user.username,
                module="个人中心",
                summary="更新个人资料",
                method="PUT",
                path="/api/v1/base/profile",
                status=200,
                response_time=18,
                ip_address="10.0.0.8",
            )
            await AuditLog.create(
                request_id="req-deleted-002",
                user_id=normal_user.id,
                username=normal_user.username,
                module="个人中心",
                summary="已软删除记录",
                method="POST",
                path="/api/v1/base/update_password",
                status=200,
                response_time=25,
                is_deleted=True,
            )
            await AuditLog.create(
                request_id="req-super-003",
                user_id=super_user.id,
                username=super_user.username,
                module="角色管理",
                summary="更新角色",
                method="POST",
                path="/api/v1/role/update",
                status=200,
                response_time=31,
            )

            # Verify /base/userinfo hides sequential id and exposes public uuid.
            self_info = await auth_service.get_current_user_info(normal_user)
            self.assertNotIn("id", self_info)
            self.assertEqual(self_info["uuid"], normal_user.uuid)
            self.assertNotIn("password", self_info)

            normal_overview = await auth_service.get_profile_overview(normal_user)
            self.assertNotIn("id", normal_overview["user"])
            self.assertEqual(normal_overview["user"]["uuid"], normal_user.uuid)
            self.assertNotIn("password", normal_overview["user"])
            self.assertEqual(
                normal_overview["roles"],
                [{"name": "用户运营", "desc": "可查看用户列表"}],
            )
            self.assertEqual(
                normal_overview["permission_summary"],
                {
                    "is_superuser": False,
                    "role_count": 1,
                    "menu_count": 2,
                    "api_count": 1,
                    "scope_label": "按绑定角色聚合授权",
                },
            )
            self.assertEqual(len(normal_overview["recent_activities"]), 1)
            self.assertNotIn("id", normal_overview["recent_activities"][0])
            self.assertEqual(normal_overview["recent_activities"][0]["request_id"], "req-normal-001")
            self.assertEqual(normal_overview["recent_activities"][0]["summary"], "更新个人资料")
            self.assertEqual(normal_overview["recent_activities"][0]["ip_address"], "10.0.0.8")

            super_overview = await auth_service.get_profile_overview(super_user)
            self.assertNotIn("id", super_overview["user"])
            self.assertEqual(super_overview["user"]["uuid"], super_user.uuid)
            self.assertEqual(
                super_overview["permission_summary"],
                {
                    "is_superuser": True,
                    "role_count": 0,
                    "menu_count": len(ASSIGNABLE_MENU_PATHS),
                    "api_count": 2,
                    "scope_label": "超级管理员（全量系统权限）",
                },
            )
            self.assertEqual(api_b.path, "/api/v1/role/list")

        run_db_scenario(scenario())


if __name__ == "__main__":
    unittest.main()

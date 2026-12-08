from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    dialect = getattr(getattr(db, "capabilities", None), "dialect", "sqlite")
    if dialect == "mysql":
        return """
        DELETE a1 FROM `sys_api` a1
        INNER JOIN `sys_api` a2
        WHERE a1.`id` > a2.`id` AND a1.`method` = a2.`method` AND a1.`path` = a2.`path`;
        ALTER TABLE `sys_api` ADD UNIQUE INDEX `uid_sys_api_method_path_8f2c1a` (`method`, `path`);
        ALTER TABLE `sys_audit_log` ADD INDEX `idx_sys_audit_l_deleted_created_id` (`is_deleted`, `created_at`, `id`);
        ALTER TABLE `sys_audit_log` ADD INDEX `idx_sys_audit_l_user_deleted_created` (`user_id`, `is_deleted`, `created_at`);"""

    if dialect == "postgres":
        return """
        DELETE FROM "sys_api" a
        USING "sys_api" b
        WHERE a."id" > b."id" AND a."method" = b."method" AND a."path" = b."path";
        CREATE UNIQUE INDEX IF NOT EXISTS "uid_sys_api_method_path_8f2c1a" ON "sys_api" ("method", "path");
        DROP INDEX IF EXISTS "idx_sys_audit_l_user_ag_3f9f35";
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_deleted_created_id" ON "sys_audit_log" ("is_deleted", "created_at", "id");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_user_deleted_created" ON "sys_audit_log" ("user_id", "is_deleted", "created_at");"""

    return """
        DELETE FROM "sys_api"
        WHERE "id" NOT IN (SELECT MIN("id") FROM "sys_api" GROUP BY "method", "path");
        CREATE UNIQUE INDEX IF NOT EXISTS "uid_sys_api_method_path_8f2c1a" ON "sys_api" ("method", "path");
        DROP INDEX IF EXISTS "idx_sys_audit_l_user_ag_3f9f35";
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_deleted_created_id" ON "sys_audit_log" ("is_deleted", "created_at", "id");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_user_deleted_created" ON "sys_audit_log" ("user_id", "is_deleted", "created_at");"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    dialect = getattr(getattr(db, "capabilities", None), "dialect", "sqlite")
    if dialect == "mysql":
        return """
        ALTER TABLE `sys_audit_log` DROP INDEX `idx_sys_audit_l_user_deleted_created`;
        ALTER TABLE `sys_audit_log` DROP INDEX `idx_sys_audit_l_deleted_created_id`;
        ALTER TABLE `sys_api` DROP INDEX `uid_sys_api_method_path_8f2c1a`;"""

    return """
        DROP INDEX IF EXISTS "idx_sys_audit_l_user_deleted_created";
        DROP INDEX IF EXISTS "idx_sys_audit_l_deleted_created_id";
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_user_ag_3f9f35" ON "sys_audit_log" ("user_agent");
        DROP INDEX IF EXISTS "uid_sys_api_method_path_8f2c1a";"""


MODELS_STATE = (
    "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"
    "/wAjfx5i"
)

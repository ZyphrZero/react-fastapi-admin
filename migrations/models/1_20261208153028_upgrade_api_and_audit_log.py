from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    dialect = getattr(getattr(db, "capabilities", None), "dialect", "sqlite")
    if dialect == "postgres":
        return """
        ALTER TABLE "sys_api" ADD "is_customized" BOOL NOT NULL DEFAULT FALSE;
        ALTER TABLE "sys_audit_log" ADD "response_headers" JSONB;
        ALTER TABLE "sys_audit_log" ADD "request_id" VARCHAR(64) NOT NULL DEFAULT '';
        ALTER TABLE "sys_audit_log" ADD "request_headers" JSONB;
        ALTER TABLE "sys_audit_log" ADD "request_body" JSONB;
        ALTER TABLE "sys_audit_log" ADD "error_msg" VARCHAR(500) NOT NULL DEFAULT '';
        ALTER TABLE "sys_audit_log" ADD "route_path" VARCHAR(255) NOT NULL DEFAULT '';
        ALTER TABLE "sys_audit_log" ADD "query_params" JSONB;
        ALTER TABLE "sys_audit_log" ADD "response_code" INT;
        ALTER TABLE "sys_audit_log" DROP COLUMN "request_args";
        CREATE INDEX IF NOT EXISTS "idx_sys_api_is_cust_71c599" ON "sys_api" ("is_customized");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_request_9988d0" ON "sys_audit_log" ("request_id");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_route_p_c232a8" ON "sys_audit_log" ("route_path");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_respons_5e61ea" ON "sys_audit_log" ("response_code");"""

    if dialect == "mysql":
        return """
        ALTER TABLE `sys_api` ADD `is_customized` BOOL NOT NULL DEFAULT 0;
        ALTER TABLE `sys_audit_log` ADD `response_headers` JSON;
        ALTER TABLE `sys_audit_log` ADD `request_id` VARCHAR(64) NOT NULL DEFAULT '';
        ALTER TABLE `sys_audit_log` ADD `request_headers` JSON;
        ALTER TABLE `sys_audit_log` ADD `request_body` JSON;
        ALTER TABLE `sys_audit_log` ADD `error_msg` VARCHAR(500) NOT NULL DEFAULT '';
        ALTER TABLE `sys_audit_log` ADD `route_path` VARCHAR(255) NOT NULL DEFAULT '';
        ALTER TABLE `sys_audit_log` ADD `query_params` JSON;
        ALTER TABLE `sys_audit_log` ADD `response_code` INT;
        ALTER TABLE `sys_audit_log` DROP COLUMN `request_args`;
        ALTER TABLE `sys_api` ADD INDEX `idx_sys_api_is_cust_71c599` (`is_customized`);
        ALTER TABLE `sys_audit_log` ADD INDEX `idx_sys_audit_l_request_9988d0` (`request_id`);
        ALTER TABLE `sys_audit_log` ADD INDEX `idx_sys_audit_l_route_p_c232a8` (`route_path`);
        ALTER TABLE `sys_audit_log` ADD INDEX `idx_sys_audit_l_respons_5e61ea` (`response_code`);"""

    return """
        ALTER TABLE "sys_api" ADD "is_customized" INT NOT NULL DEFAULT 0 /* 是否自定义描述或模块标签 */;
        ALTER TABLE "sys_audit_log" ADD "response_headers" JSON /* 关键响应头快照 */;
        ALTER TABLE "sys_audit_log" ADD "request_id" VARCHAR(64) NOT NULL DEFAULT '' /* 请求追踪ID */;
        ALTER TABLE "sys_audit_log" ADD "request_headers" JSON /* 脱敏请求头快照 */;
        ALTER TABLE "sys_audit_log" ADD "request_body" JSON /* 请求体载荷 */;
        ALTER TABLE "sys_audit_log" ADD "error_msg" VARCHAR(500) NOT NULL DEFAULT '' /* 业务错误或异常诊断摘要 */;
        ALTER TABLE "sys_audit_log" ADD "route_path" VARCHAR(255) NOT NULL DEFAULT '' /* 匹配路由模板 */;
        ALTER TABLE "sys_audit_log" ADD "query_params" JSON /* URL查询参数 */;
        ALTER TABLE "sys_audit_log" ADD "response_code" INT /* 业务响应码 */;
        ALTER TABLE "sys_audit_log" DROP COLUMN "request_args";
        CREATE INDEX IF NOT EXISTS "idx_sys_api_is_cust_71c599" ON "sys_api" ("is_customized");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_request_9988d0" ON "sys_audit_log" ("request_id");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_route_p_c232a8" ON "sys_audit_log" ("route_path");
        CREATE INDEX IF NOT EXISTS "idx_sys_audit_l_respons_5e61ea" ON "sys_audit_log" ("response_code");"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    dialect = getattr(getattr(db, "capabilities", None), "dialect", "sqlite")
    if dialect == "mysql":
        return """
        ALTER TABLE `sys_audit_log` DROP INDEX `idx_sys_audit_l_respons_5e61ea`;
        ALTER TABLE `sys_audit_log` DROP INDEX `idx_sys_audit_l_route_p_c232a8`;
        ALTER TABLE `sys_audit_log` DROP INDEX `idx_sys_audit_l_request_9988d0`;
        ALTER TABLE `sys_api` DROP INDEX `idx_sys_api_is_cust_71c599`;
        ALTER TABLE `sys_api` DROP COLUMN `is_customized`;
        ALTER TABLE `sys_audit_log` ADD `request_args` JSON;
        ALTER TABLE `sys_audit_log` DROP COLUMN `response_headers`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `request_id`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `request_headers`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `request_body`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `error_msg`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `route_path`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `query_params`;
        ALTER TABLE `sys_audit_log` DROP COLUMN `response_code`;"""

    return """
        DROP INDEX IF EXISTS "idx_sys_audit_l_respons_5e61ea";
        DROP INDEX IF EXISTS "idx_sys_audit_l_route_p_c232a8";
        DROP INDEX IF EXISTS "idx_sys_audit_l_request_9988d0";
        DROP INDEX IF EXISTS "idx_sys_api_is_cust_71c599";
        ALTER TABLE "sys_api" DROP COLUMN "is_customized";
        ALTER TABLE "sys_audit_log" ADD "request_args" JSON /* 请求参数 */;
        ALTER TABLE "sys_audit_log" DROP COLUMN "response_headers";
        ALTER TABLE "sys_audit_log" DROP COLUMN "request_id";
        ALTER TABLE "sys_audit_log" DROP COLUMN "request_headers";
        ALTER TABLE "sys_audit_log" DROP COLUMN "request_body";
        ALTER TABLE "sys_audit_log" DROP COLUMN "error_msg";
        ALTER TABLE "sys_audit_log" DROP COLUMN "route_path";
        ALTER TABLE "sys_audit_log" DROP COLUMN "query_params";
        ALTER TABLE "sys_audit_log" DROP COLUMN "response_code";"""


MODELS_STATE = (
    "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"
    "4Re176S8umExe/4f0lNoLw=="
)

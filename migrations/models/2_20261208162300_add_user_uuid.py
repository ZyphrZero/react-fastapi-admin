import secrets

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True
_UID_ALPHABET = "23456789abcdefghijkmnopqrstuvwxyz"


def _make_short_uid(seen: set[str]) -> str:
    while True:
        candidate = "".join(secrets.choice(_UID_ALPHABET) for _ in range(10))
        if candidate not in seen:
            seen.add(candidate)
            return candidate


async def upgrade(db: BaseDBAsyncClient) -> str:
    dialect = getattr(getattr(db, "capabilities", None), "dialect", "sqlite")
    quote = "`" if dialect == "mysql" else '"'
    rows = await db.execute_query_dict(f"SELECT {quote}id{quote} FROM {quote}sys_user{quote}")
    seen: set[str] = set()
    if dialect == "mysql":
        statements = [
            "ALTER TABLE `sys_user` ADD `uuid` VARCHAR(36);",
            *(
                f"UPDATE `sys_user` SET `uuid` = '{_make_short_uid(seen)}' WHERE `id` = {int(row['id'])};"
                for row in rows
            ),
            "ALTER TABLE `sys_user` MODIFY COLUMN `uuid` VARCHAR(36) NOT NULL;",
            "ALTER TABLE `sys_user` ADD UNIQUE INDEX `uid_sys_user_uuid_69d0ec` (`uuid`);",
        ]
        return "\n        ".join(statements)

    if dialect == "postgres":
        statements = [
            'ALTER TABLE "sys_user" ADD "uuid" VARCHAR(36);',
            *(
                f'UPDATE "sys_user" SET "uuid" = \'{_make_short_uid(seen)}\' WHERE "id" = {int(row["id"])};'
                for row in rows
            ),
            'ALTER TABLE "sys_user" ALTER COLUMN "uuid" SET NOT NULL;',
            'CREATE UNIQUE INDEX IF NOT EXISTS "uid_sys_user_uuid_69d0ec" ON "sys_user" ("uuid");',
        ]
        return "\n        ".join(statements)

    statements = [
        'ALTER TABLE "sys_user" ADD "uuid" VARCHAR(36) /* 用户对外UUID标识 */;',
        *(f'UPDATE "sys_user" SET "uuid" = \'{_make_short_uid(seen)}\' WHERE "id" = {int(row["id"])};' for row in rows),
        'CREATE UNIQUE INDEX IF NOT EXISTS "uid_sys_user_uuid_69d0ec" ON "sys_user" ("uuid");',
    ]
    return "\n        ".join(statements)


async def downgrade(db: BaseDBAsyncClient) -> str:
    dialect = getattr(getattr(db, "capabilities", None), "dialect", "sqlite")
    if dialect == "mysql":
        return """
        ALTER TABLE `sys_user` DROP INDEX `uid_sys_user_uuid_69d0ec`;
        ALTER TABLE `sys_user` DROP COLUMN `uuid`;"""

    return """
        DROP INDEX IF EXISTS "uid_sys_user_uuid_69d0ec";
        ALTER TABLE "sys_user" DROP COLUMN "uuid";"""


MODELS_STATE = (
    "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"
    "txCiqHL8YZflP7TmrhGzazl/8BvfXw3Q=="
)

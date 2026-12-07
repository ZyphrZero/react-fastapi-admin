import pytest
from pydantic import ValidationError

from app.settings.config import Settings


class TestDatabaseCharsetValidator:
    def test_mysql_with_wrong_charset_rejected(self) -> None:
        with pytest.raises(ValidationError, match="utf8mb4"):
            Settings(_env_file=None, DB_CONNECTION="mysql", DB_CHARSET="latin1")

    def test_mysql_with_utf8mb4_accepted(self) -> None:
        settings = Settings(_env_file=None, DB_CONNECTION="mysql", DB_CHARSET="utf8mb4")
        assert settings.DB_CHARSET == "utf8mb4"
        assert settings.tortoise_orm["connections"]["mysql"]["credentials"]["charset"] == "utf8mb4"

    def test_postgres_uses_configured_schema(self) -> None:
        settings = Settings(_env_file=None, DB_CONNECTION="postgres", DB_DATABASE_SCHEMA="app_schema")
        assert settings.tortoise_orm["connections"]["postgres"]["credentials"]["schema"] == "app_schema"

    def test_sqlite_not_affected_by_charset_rule(self) -> None:
        settings = Settings(_env_file=None, DB_CONNECTION="sqlite", DB_CHARSET="latin1")
        assert settings.DB_CONNECTION == "sqlite"

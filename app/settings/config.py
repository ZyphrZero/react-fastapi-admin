import re
import secrets
from pathlib import Path
from typing import List, Optional
from urllib.parse import quote_plus

from pydantic import Field, PrivateAttr, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_SAFE_LOG_DIR_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_FORBIDDEN_LOGS_ROOT_TOP_DIRS = frozenset(
    {
        "storage",
        "web",
        "exports",
        "migrations",
        "deploy",
        "docs",
        ".git",
        "node_modules",
        ".venv",
        "venv",
    }
)
_ALLOWED_DB_SSLMODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})


def validate_logs_root_dir(base_dir: Path, raw_logs_root: str) -> str:
    """Validate that LOGS_ROOT is a safe project-relative directory outside public/system trees."""
    cleaned = (raw_logs_root or "").strip()
    if not cleaned:
        raise ValueError("日志目录不能为空")
    if "\\" in cleaned or ":" in cleaned or cleaned.startswith("/"):
        raise ValueError("日志目录仅允许相对路径且不能包含反斜杠、盘符或前导斜杠")

    normalized = cleaned.strip("/")
    if not normalized:
        raise ValueError("日志目录不能指向项目根目录")

    parts = [part for part in normalized.split("/") if part]
    if not parts or any(part in {".", ".."} or not _SAFE_LOG_DIR_SEGMENT_RE.match(part) for part in parts):
        raise ValueError("日志目录包含非法路径片段")

    first = parts[0].lower()
    if first in _FORBIDDEN_LOGS_ROOT_TOP_DIRS:
        raise ValueError(f"日志目录不允许指向受保护或公开目录: {parts[0]}")
    if first == "app" and (len(parts) < 2 or parts[1].lower() != "logs"):
        raise ValueError("app/ 下的日志目录仅允许位于 app/logs 内")

    safe_rel = "/".join(parts)
    resolved_base = base_dir.resolve()
    resolved_target = (resolved_base / safe_rel).resolve()
    if resolved_target == resolved_base or not resolved_target.is_relative_to(resolved_base):
        raise ValueError("日志目录超出项目根目录范围")

    return safe_rel


def get_root_path() -> Path:
    """Return the project root path."""
    return Path(__file__).parent.parent.parent.resolve()


def ensure_path(path: str, create_parent: bool = True, base_dir: Optional[Path] = None) -> Path:
    """
    Build a project-relative path with cross-platform pathlib handling.

    Args:
        path: Relative path.
        create_parent: Whether to create the parent directory. Defaults to True.
        base_dir: Optional project root override (defaults to `get_root_path()`).
    """
    root = (base_dir or get_root_path()).resolve()
    full_path = root / path
    if create_parent:
        full_path.parent.mkdir(parents=True, exist_ok=True)
    return full_path


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore")

    # Core application settings.
    APP_ENV: str = Field(default="dev", description="应用环境（dev/prod）")
    VERSION: str = Field(default="0.1.0", description="应用版本")
    APP_TITLE: str = Field(default="React FastAPI Admin", description="应用标题")
    PROJECT_NAME: str = Field(default="React FastAPI Admin", description="项目名称")
    APP_DESCRIPTION: str = Field(default="React FastAPI Admin Description", description="应用描述")
    DEBUG: bool = Field(default=False, description="调试模式")
    NOTIFICATION_POSITION: str = Field(default="top-right", description="前端通知显示位置")
    NOTIFICATION_DURATION: int = Field(default=4000, description="前端通知显示时长（毫秒）")
    NOTIFICATION_VISIBLE_TOASTS: int = Field(default=3, description="前端同时显示通知数量")
    HOST: str = Field(default="0.0.0.0", description="服务监听地址")
    PORT: int = Field(default=9999, description="服务监听端口")
    SERVER_RELOAD: Optional[bool] = Field(default=None, description="是否启用服务热重载")
    SERVER_WORKERS: Optional[int] = Field(default=None, description="服务工作进程数（留空按平台与数据库自动推导）")

    # Runtime-managed UI settings. These are intentionally not loaded from environment variables.
    _login_page_image_url: str = PrivateAttr(default="")
    _login_page_image_mode: str = PrivateAttr(default="contain")
    _login_page_image_zoom: float = PrivateAttr(default=1.0)
    _login_page_image_position_x: float = PrivateAttr(default=50.0)
    _login_page_image_position_y: float = PrivateAttr(default=50.0)

    # CORS settings.
    CORS_ORIGINS: List[str] = Field(default_factory=list, description="CORS 允许的来源")
    CORS_ALLOW_CREDENTIALS: bool = Field(default=True, description="CORS 允许凭证")
    CORS_ALLOW_METHODS: List[str] = Field(default=["*"], description="CORS 允许的方法")
    CORS_ALLOW_HEADERS: List[str] = Field(default=["*"], description="CORS 允许的头部")

    # Path settings.
    BASE_DIR: Path = Field(default_factory=get_root_path, description="项目根目录")
    LOGS_ROOT: str = Field(default="app/logs", description="日志目录")

    # Logging settings.
    LOG_RETENTION_DAYS: int = Field(default=7, description="日志保留天数")
    LOG_ROTATION: str = Field(default="1 day", description="日志轮转周期")
    LOG_MAX_FILE_SIZE: str = Field(default="10 MB", description="单个日志文件最大大小")
    LOG_ENABLE_ACCESS_LOG: bool = Field(default=True, description="是否启用访问日志")

    # Security settings.
    SECRET_KEY: str = Field(default="", description="应用密钥")
    JWT_ALGORITHM: str = Field(default="HS256", description="JWT 算法")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, description="JWT 访问令牌过期时间（分钟）")
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, description="JWT 刷新令牌过期时间（天）")
    REFRESH_TOKEN_COOKIE_NAME: str = Field(default="refresh_token", description="刷新令牌 Cookie 名称")
    REFRESH_TOKEN_COOKIE_SECURE: Optional[bool] = Field(default=None, description="刷新令牌 Cookie 是否仅限 HTTPS")
    REFRESH_TOKEN_COOKIE_SAMESITE: str = Field(default="lax", description="刷新令牌 Cookie SameSite 策略")

    # IP allowlist settings.
    IP_WHITELIST: str = Field(default="", description="IP 白名单字符串")
    TRUST_PROXY_HEADERS: bool = Field(default=False, description="是否信任代理请求头中的客户端 IP")
    TRUSTED_PROXY_IPS: str = Field(default="", description="可信代理 IP 列表，逗号分隔")

    # Rate-limit settings.
    RATE_LIMIT_ENABLED: bool = Field(default=True, description="是否启用请求频率限制")
    RATE_LIMIT_MAX_REQUESTS: int = Field(default=60, description="时间窗口内最大请求数")
    RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, description="时间窗口大小（秒）")
    AUTH_RATE_LIMIT_MAX_REQUESTS: int = Field(default=15, ge=1, le=1000, description="认证接口时间窗口内最大请求数")
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=86400, description="认证接口限流时间窗口（秒）")

    # Registration settings.
    REGISTRATION_ENABLED: bool = Field(default=False, description="是否开放用户自主注册")

    # Password policy settings.
    PASSWORD_MIN_LENGTH: int = Field(default=8, ge=6, le=72, description="密码最小长度")
    PASSWORD_REQUIRE_UPPERCASE: bool = Field(default=True, description="是否要求包含大写字母")
    PASSWORD_REQUIRE_LOWERCASE: bool = Field(default=True, description="是否要求包含小写字母")
    PASSWORD_REQUIRE_DIGITS: bool = Field(default=True, description="是否要求包含数字")
    PASSWORD_REQUIRE_SPECIAL: bool = Field(default=True, description="是否要求包含特殊字符")

    # Initial administrator settings.
    INITIAL_ADMIN_USERNAME: str = Field(default="admin", description="初始管理员用户名")
    INITIAL_ADMIN_EMAIL: str = Field(default="admin@example.com", description="初始管理员邮箱")
    INITIAL_ADMIN_NICKNAME: str = Field(default="admin", description="初始管理员昵称")
    INITIAL_ADMIN_PASSWORD: str = Field(default="", description="初始管理员密码，留空时首次引导自动生成")

    # Database settings.
    DB_CONNECTION: str = Field(default="sqlite", description="数据库连接类型")
    DB_FILE: str = Field(default="db.sqlite3", description="SQLite 数据库文件名")

    # MySQL/PostgreSQL settings.
    DB_HOST: str = Field(default="localhost", description="数据库主机")
    DB_PORT: int = Field(default=3306, description="数据库端口")
    DB_USERNAME: str = Field(default="root", description="数据库用户名")
    DB_PASSWORD: str = Field(default="", description="数据库密码")
    DB_DATABASE: str = Field(default="fastapi_admin", description="数据库名称")
    DB_DATABASE_SCHEMA: str = Field(default="public", description="数据库模式名")
    DB_CHARSET: str = Field(default="utf8mb4", description="数据库字符集")
    DB_SSLMODE: str = Field(default="disable", description="数据库 TLS 模式")

    # Redis settings (disabled by default; install optional extra `redis` when enabling).
    REDIS_ENABLED: bool = Field(default=False, description="是否启用 Redis")
    REDIS_HOST: str = Field(default="localhost", description="Redis 主机")
    REDIS_PORT: int = Field(default=6379, description="Redis 端口")
    REDIS_DB: int = Field(default=0, description="Redis 数据库索引")
    REDIS_PASSWORD: str = Field(default="", description="Redis 密码")
    REDIS_SSL: bool = Field(default=False, description="Redis 是否启用 SSL/TLS")
    REDIS_PREFIX: str = Field(default="rbac:", description="Redis 键前缀")
    AUTH_USER_CACHE_TTL: int = Field(default=600, description="认证用户缓存 TTL（秒），REDIS_ENABLED 时生效")

    # Date and time formatting.
    DATETIME_FORMAT: str = Field(default="%Y-%m-%d %H:%M:%S", description="日期时间格式")

    # TaskIQ async task settings (disabled by default; install optional extra `taskiq` when enabling).
    TASKIQ_AUTOSTART: bool = Field(default=False, description="是否随后端进程内嵌启动 TaskIQ worker 与 scheduler")
    TASKIQ_WORKERS: int = Field(default=2, description="TaskIQ worker 进程数")
    TASKIQ_QUEUE_NAME: str = Field(default="default", description="TaskIQ Redis 队列名称")
    TASKIQ_RESULT_DB: Optional[int] = Field(default=None, description="TaskIQ 结果后端 Redis DB（留空自动推算）")

    # MinIO object storage settings (disabled by default; install optional extra `minio` when enabling).
    MINIO_ENABLED: bool = Field(default=False, description="是否启用 MinIO 对象存储")
    MINIO_ENDPOINT: str = Field(default="localhost:9000", description="MinIO 主机")
    MINIO_ACCESS_KEY: str = Field(default="", description="MinIO 访问密钥")
    MINIO_SECRET_KEY: str = Field(default="", description="MinIO 密钥")
    MINIO_BUCKET_NAME: str = Field(default="app", description="MinIO 默认存储桶名称")
    MINIO_BUCKET_TMP: str = Field(default="app-tmp", description="MinIO 临时对象桶（按保留期回收）")
    MINIO_SECURE: bool = Field(default=False, description="MinIO 是否使用 HTTPS")
    MINIO_URL_EXPIRES: int = Field(default=300, description="预签名 URL 有效期（秒）")
    MINIO_CONNECTION_TIMEOUT: float = Field(default=5.0, description="MinIO 客户端连接超时（秒）")
    TMP_RETAIN_HOURS: int = Field(default=48, ge=1, le=87600, description="临时对象保留期（小时），超期由回收任务删除")

    @field_validator(
        "APP_ENV",
        "SERVER_RELOAD",
        "SERVER_WORKERS",
        "REFRESH_TOKEN_COOKIE_SECURE",
        mode="before",
    )
    @classmethod
    def normalize_settings_inputs(cls, value: object, info) -> object:
        """Normalize setting inputs before standard validation."""
        if info.field_name == "APP_ENV":
            if not isinstance(value, str):
                raise ValueError("APP_ENV 必须为 dev 或 prod")

            normalized = value.strip().lower()
            if normalized not in {"dev", "prod"}:
                raise ValueError("APP_ENV 仅支持 dev 或 prod")
            return normalized

        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
        return value

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        insecure_secret_keys = {
            "",
            "3488a63e1765035d386f05409663f55c83bfae3b3c61a932744b20ad14244dcf",
            "your_production_secret_key",
            "replace_with_a_random_64_char_secret_key_before_startup",
            "replace_with_a_secure_random_64_char_secret_key",
        }

        lowered_secret = self.SECRET_KEY.strip().lower()
        is_placeholder_secret = (
            self.SECRET_KEY in insecure_secret_keys
            or lowered_secret.startswith("replace_with_")
            or lowered_secret.startswith("change_me")
        )
        if is_placeholder_secret:
            if self.is_development:
                self.SECRET_KEY = secrets.token_hex(32)
            else:
                raise ValueError("生产环境必须显式配置安全的 SECRET_KEY")

        if len(self.SECRET_KEY) < 32:
            raise ValueError("SECRET_KEY 长度不能少于 32 个字符")

        if self.is_production and self.DEBUG:
            raise ValueError("生产环境必须关闭 DEBUG")

        allowed_jwt_algorithms = {"HS256", "HS384", "HS512"}
        if self.JWT_ALGORITHM not in allowed_jwt_algorithms:
            raise ValueError(f"JWT_ALGORITHM 仅支持对称算法: {', '.join(sorted(allowed_jwt_algorithms))}")

        allowed_same_site_values = {"lax", "strict", "none"}
        if self.REFRESH_TOKEN_COOKIE_SAMESITE.lower() not in allowed_same_site_values:
            raise ValueError("REFRESH_TOKEN_COOKIE_SAMESITE 必须为 lax、strict 或 none")
        self.REFRESH_TOKEN_COOKIE_SAMESITE = self.REFRESH_TOKEN_COOKIE_SAMESITE.lower()

        if self.REFRESH_TOKEN_COOKIE_SAMESITE == "none" and not self.refresh_token_cookie_secure:
            raise ValueError("REFRESH_TOKEN_COOKIE_SAMESITE=none 时必须启用 REFRESH_TOKEN_COOKIE_SECURE=true")

        normalized_origins = [origin.strip() for origin in self.CORS_ORIGINS if origin and origin.strip()]
        self.CORS_ORIGINS = normalized_origins
        if self.CORS_ALLOW_CREDENTIALS and "*" in self.CORS_ORIGINS:
            raise ValueError("CORS_ALLOW_CREDENTIALS=True 时禁止将 CORS_ORIGINS 配置为 '*'")

        if self.SERVER_WORKERS is not None and self.SERVER_WORKERS < 1:
            raise ValueError("SERVER_WORKERS 必须为大于等于 1 的整数")

        if self.TRUST_PROXY_HEADERS and not self.trusted_proxy_ips:
            raise ValueError("启用 TRUST_PROXY_HEADERS 时必须显式配置 TRUSTED_PROXY_IPS")

        self.LOGS_ROOT = validate_logs_root_dir(self.BASE_DIR, self.LOGS_ROOT)

        return self

    @model_validator(mode="after")
    def validate_database_settings(self) -> "Settings":
        """Validate database dialect constraints."""
        allowed_db_connections = {"sqlite", "mysql", "postgres"}
        if self.DB_CONNECTION not in allowed_db_connections:
            raise ValueError(f"DB_CONNECTION 仅支持 sqlite、mysql 或 postgres（当前: {self.DB_CONNECTION}）")
        if self.DB_CONNECTION == "mysql" and self.DB_CHARSET != "utf8mb4":
            raise ValueError(f"DB_CONNECTION=mysql 时 DB_CHARSET 必须为 utf8mb4（当前: {self.DB_CHARSET}）")
        normalized_sslmode = (self.DB_SSLMODE or "disable").strip().lower()
        if normalized_sslmode not in _ALLOWED_DB_SSLMODES:
            raise ValueError(f"DB_SSLMODE 仅支持: {', '.join(sorted(_ALLOWED_DB_SSLMODES))}")
        self.DB_SSLMODE = normalized_sslmode
        return self

    @computed_field
    @property
    def logs_path(self) -> Path:
        """Return the log directory path."""
        return ensure_path(self.LOGS_ROOT, base_dir=self.BASE_DIR)

    @computed_field
    @property
    def storage_root_path(self) -> Path:
        """Return the static storage root path without creating it automatically."""
        return ensure_path("storage", create_parent=False, base_dir=self.BASE_DIR)

    @computed_field
    @property
    def ip_whitelist(self) -> List[str]:
        """Return the IP allowlist."""
        if not self.IP_WHITELIST:
            return []
        return [ip.strip() for ip in self.IP_WHITELIST.split(",") if ip.strip()]

    @computed_field
    @property
    def trusted_proxy_ips(self) -> List[str]:
        """Return the trusted proxy IP list."""
        if not self.TRUSTED_PROXY_IPS:
            return []
        return [ip.strip() for ip in self.TRUSTED_PROXY_IPS.split(",") if ip.strip()]

    @computed_field
    @property
    def is_production(self) -> bool:
        """Return whether the current environment is production."""
        return self.APP_ENV == "prod"

    @computed_field
    @property
    def is_development(self) -> bool:
        """Return whether the current environment is development."""
        return self.APP_ENV == "dev"

    @computed_field
    @property
    def server_reload_enabled(self) -> bool:
        """Return whether hot reload should be enabled for the current environment and settings."""
        if self.SERVER_RELOAD is not None:
            return self.SERVER_RELOAD
        return self.is_development

    @computed_field
    @property
    def refresh_token_cookie_secure(self) -> bool:
        """Return whether the refresh-token cookie should be HTTPS-only."""
        if self.REFRESH_TOKEN_COOKIE_SECURE is not None:
            return self.REFRESH_TOKEN_COOKIE_SECURE
        return self.is_production

    @property
    def LOGIN_PAGE_IMAGE_URL(self) -> str:
        """Return the runtime login-page image URL."""
        return self._login_page_image_url

    @LOGIN_PAGE_IMAGE_URL.setter
    def LOGIN_PAGE_IMAGE_URL(self, value: object) -> None:
        self._login_page_image_url = "" if value is None else str(value).strip()

    @property
    def LOGIN_PAGE_IMAGE_MODE(self) -> str:
        """Return the runtime login-page image mode."""
        return self._login_page_image_mode

    @LOGIN_PAGE_IMAGE_MODE.setter
    def LOGIN_PAGE_IMAGE_MODE(self, value: object) -> None:
        if value is None:
            normalized = ""
        elif hasattr(value, "value"):
            normalized = str(value.value).strip()
        else:
            normalized = str(value).strip()
        self._login_page_image_mode = normalized or "contain"

    @property
    def LOGIN_PAGE_IMAGE_ZOOM(self) -> float:
        """Return the runtime login-page image zoom."""
        return self._login_page_image_zoom

    @LOGIN_PAGE_IMAGE_ZOOM.setter
    def LOGIN_PAGE_IMAGE_ZOOM(self, value: object) -> None:
        self._login_page_image_zoom = 1.0 if value is None else float(value)

    @property
    def LOGIN_PAGE_IMAGE_POSITION_X(self) -> float:
        """Return the runtime login-page image horizontal position."""
        return self._login_page_image_position_x

    @LOGIN_PAGE_IMAGE_POSITION_X.setter
    def LOGIN_PAGE_IMAGE_POSITION_X(self, value: object) -> None:
        self._login_page_image_position_x = 50.0 if value is None else float(value)

    @property
    def LOGIN_PAGE_IMAGE_POSITION_Y(self) -> float:
        """Return the runtime login-page image vertical position."""
        return self._login_page_image_position_y

    @LOGIN_PAGE_IMAGE_POSITION_Y.setter
    def LOGIN_PAGE_IMAGE_POSITION_Y(self, value: object) -> None:
        self._login_page_image_position_y = 50.0 if value is None else float(value)

    @computed_field
    @property
    def tortoise_orm(self) -> dict:
        """Build the Tortoise ORM configuration dynamically for the active database dialect only."""
        connections: dict = {}
        if self.DB_CONNECTION == "sqlite":
            connections["sqlite"] = {
                "engine": "tortoise.backends.sqlite",
                "credentials": {"file_path": str(self.BASE_DIR / self.DB_FILE)},
            }
        elif self.DB_CONNECTION == "mysql":
            mysql_credentials: dict = {
                "host": self.DB_HOST,
                "port": self.DB_PORT,
                "user": self.DB_USERNAME,
                "password": self.DB_PASSWORD,
                "database": self.DB_DATABASE,
                "charset": self.DB_CHARSET,
            }
            if self.DB_SSLMODE not in {"disable", "allow"}:
                mysql_credentials["ssl"] = True
            connections["mysql"] = {
                "engine": "tortoise.backends.mysql",
                "credentials": mysql_credentials,
            }
        elif self.DB_CONNECTION == "postgres":
            pg_credentials: dict = {
                "host": self.DB_HOST,
                "port": self.DB_PORT,
                "user": self.DB_USERNAME,
                "password": self.DB_PASSWORD,
                "database": self.DB_DATABASE,
                "schema": self.DB_DATABASE_SCHEMA if self.DB_DATABASE_SCHEMA else "public",
            }
            if self.DB_SSLMODE != "disable":
                pg_credentials["ssl"] = self.DB_SSLMODE
            connections["postgres"] = {
                "engine": "tortoise.backends.asyncpg",
                "credentials": pg_credentials,
            }

        return {
            "connections": connections,
            "apps": {
                "models": {
                    "models": ["app.models", "aerich.models"],
                    "default_connection": self.DB_CONNECTION,
                },
            },
            "use_tz": False,
            "timezone": "Asia/Shanghai",
        }

    def model_post_init(self, __context) -> None:
        """Post-initialization processing for the settings model."""
        # Ensure the log directory exists. This is required.
        self.logs_path.mkdir(parents=True, exist_ok=True)
        # Note: the storage directory is created only when it is actually needed, not during startup.

    @property
    def taskiq_queue_name(self) -> str:
        """Return normalized TaskIQ queue name with 'default' fallback."""
        return self.TASKIQ_QUEUE_NAME.strip() or "default"

    @property
    def taskiq_result_db(self) -> int:
        """Return Redis DB index for TaskIQ result backend without overflowing standard 0..15 range."""
        if self.TASKIQ_RESULT_DB is not None:
            return self.TASKIQ_RESULT_DB
        return self.REDIS_DB + 1 if self.REDIS_DB < 15 else self.REDIS_DB

    @property
    def common_redis_config(self) -> dict:
        """Return default connection configuration for CustomRedisClient."""
        return {
            "host": self.REDIS_HOST,
            "port": self.REDIS_PORT,
            "db": self.REDIS_DB,
            "password": self.REDIS_PASSWORD,
            "ssl": self.REDIS_SSL,
            "prefix": self.REDIS_PREFIX,
        }

    def get_database_url(self) -> str:
        """Return the database connection URL."""
        if self.DB_CONNECTION == "sqlite":
            return f"sqlite:///{self.BASE_DIR / self.DB_FILE}"
        elif self.DB_CONNECTION == "mysql":
            encoded_user = quote_plus(self.DB_USERNAME)
            encoded_pass = quote_plus(self.DB_PASSWORD)
            return f"mysql://{encoded_user}:{encoded_pass}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_DATABASE}"
        elif self.DB_CONNECTION == "postgres":
            encoded_user = quote_plus(self.DB_USERNAME)
            encoded_pass = quote_plus(self.DB_PASSWORD)
            return f"postgresql://{encoded_user}:{encoded_pass}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_DATABASE}"
        else:
            raise ValueError(f"不支持的数据库类型: {self.DB_CONNECTION}")

    def __repr__(self) -> str:
        return f"<Settings env={self.APP_ENV} debug={self.DEBUG} db={self.DB_CONNECTION}>"


# Global settings instance.
settings = Settings()


# Print the current runtime information.
def print_startup_info():
    """Print startup information."""
    print(f"🚀 Runtime environment: {settings.APP_ENV}")
    print(f"🔧 Debug mode: {settings.DEBUG}")
    print(f"💾 Database connection: {settings.DB_CONNECTION}")
    if settings.DB_CONNECTION == "sqlite":
        print(f"📁 SQLite database file: {settings.DB_FILE}")
    print(f"📂 Project root path: {settings.BASE_DIR}")
    print(f"📋 Log path: {settings.logs_path}")
    print(f"💾 Static storage root path: {settings.storage_root_path}")
    if settings.ip_whitelist:
        print(f"🛡️  IP allowlist: {settings.ip_whitelist}")
    print("=" * 50)


# Print startup information when the module is executed directly.
if __name__ == "__main__":
    print_startup_info()

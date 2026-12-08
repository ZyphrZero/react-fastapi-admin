import secrets

from tortoise import fields
from tortoise.queryset import Q

from app.utils.datetime_utils import app_today

from .base import AppDatetimeField, BaseModel, TimestampMixin
from .enums import MethodType

USER_PUBLIC_ID_ALPHABET = "23456789abcdefghijkmnopqrstuvwxyz"
USER_PUBLIC_ID_LENGTH = 10


def generate_user_uuid() -> str:
    return "".join(secrets.choice(USER_PUBLIC_ID_ALPHABET) for _ in range(USER_PUBLIC_ID_LENGTH))


class User(BaseModel, TimestampMixin):
    uuid = fields.CharField(
        max_length=36,
        unique=True,
        default=generate_user_uuid,
        description="用户对外UUID标识",
        db_index=True,
    )
    username = fields.CharField(max_length=20, unique=True, description="用户名称", db_index=True)
    nickname = fields.CharField(max_length=30, null=True, description="昵称", db_index=True)
    avatar = fields.CharField(max_length=500, null=True, description="头像地址")
    email = fields.CharField(max_length=255, null=True, unique=True, description="邮箱", db_index=True)
    phone = fields.CharField(max_length=20, null=True, description="电话", db_index=True)
    password = fields.CharField(max_length=128, null=True, description="密码")
    is_active = fields.BooleanField(default=True, description="是否激活", db_index=True)
    is_superuser = fields.BooleanField(default=False, description="是否为超级管理员", db_index=True)
    last_login = AppDatetimeField(null=True, description="最后登录时间", db_index=True)
    session_version = fields.IntField(default=0, description="会话版本", db_index=True)
    refresh_token_jti = fields.CharField(max_length=32, null=True, description="当前刷新令牌标识", db_index=True)
    roles = fields.ManyToManyField("models.Role", related_name="user_roles", through="sys_user_role")

    class Meta:
        table = "sys_user"


class Role(BaseModel, TimestampMixin):
    name = fields.CharField(max_length=20, unique=True, description="角色名称", db_index=True)
    desc = fields.CharField(max_length=500, null=True, description="角色描述")
    menu_paths = fields.JSONField(default=list, description="菜单权限路径")
    api_ids = fields.JSONField(default=list, description="API权限ID列表")

    class Meta:
        table = "sys_role"


class Api(BaseModel, TimestampMixin):
    path = fields.CharField(max_length=100, description="API路径", db_index=True)
    method = fields.CharEnumField(MethodType, description="请求方法", db_index=True)
    summary = fields.CharField(max_length=500, description="请求简介", db_index=True)
    tags = fields.CharField(max_length=100, description="API标签", db_index=True)
    is_customized = fields.BooleanField(default=False, description="是否自定义描述或模块标签", db_index=True)

    class Meta:
        table = "sys_api"
        unique_together = (("method", "path"),)


class RateLimitBucket(BaseModel, TimestampMixin):
    bucket_key = fields.CharField(max_length=255, unique=True, description="限流桶键", db_index=True)
    count = fields.IntField(default=0, description="窗口内请求次数")
    expires_at = fields.BigIntField(description="过期时间戳", db_index=True)

    class Meta:
        table = "sys_rate_limit_bucket"


class AuditLog(BaseModel, TimestampMixin):
    request_id = fields.CharField(max_length=64, default="", description="请求追踪ID", db_index=True)
    user_id = fields.IntField(description="用户ID", db_index=True)
    username = fields.CharField(max_length=64, default="", description="用户名称", db_index=True)
    module = fields.CharField(max_length=64, default="", description="功能模块", db_index=True)
    summary = fields.CharField(max_length=128, default="", description="请求描述", db_index=True)
    method = fields.CharField(max_length=10, default="", description="请求方法", db_index=True)
    path = fields.CharField(max_length=255, default="", description="请求路径", db_index=True)
    route_path = fields.CharField(max_length=255, default="", description="匹配路由模板", db_index=True)
    status = fields.IntField(default=-1, description="状态码", db_index=True)
    response_code = fields.IntField(null=True, description="业务响应码", db_index=True)
    response_time = fields.IntField(default=0, description="响应时间(单位ms)", db_index=True)
    query_params = fields.JSONField(null=True, description="URL查询参数")
    request_body = fields.JSONField(null=True, description="请求体载荷")
    request_headers = fields.JSONField(null=True, description="脱敏请求头快照")
    response_body = fields.JSONField(null=True, description="返回数据")
    response_headers = fields.JSONField(null=True, description="关键响应头快照")
    error_msg = fields.CharField(max_length=500, default="", description="业务错误或异常诊断摘要")
    ip_address = fields.CharField(max_length=64, default="", description="IP地址", db_index=True)
    user_agent = fields.CharField(max_length=512, default="", description="用户代理")
    operation_type = fields.CharField(max_length=32, default="", description="操作类型", db_index=True)
    log_level = fields.CharField(max_length=16, default="info", description="日志级别", db_index=True)
    is_deleted = fields.BooleanField(default=False, description="是否已删除", db_index=True)

    class Meta:
        table = "sys_audit_log"
        indexes = [
            # Create compound indexes to improve query performance.
            ("is_deleted", "created_at", "id"),
            ("user_id", "is_deleted", "created_at"),
            ("created_at", "username"),
            ("created_at", "module"),
            ("created_at", "status"),
            ("created_at", "operation_type"),
            ("created_at", "log_level"),
        ]

    async def to_dict(self):
        """Convert the model to a dictionary."""
        return {
            "id": self.id,
            "request_id": self.request_id,
            "user_id": self.user_id,
            "username": self.username,
            "module": self.module,
            "summary": self.summary,
            "method": self.method,
            "path": self.path,
            "route_path": self.route_path,
            "status": self.status,
            "response_code": self.response_code,
            "response_time": self.response_time,
            "query_params": self.query_params,
            "request_body": self.request_body,
            "request_headers": self.request_headers,
            "response_body": self.response_body,
            "response_headers": self.response_headers,
            "error_msg": self.error_msg,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "operation_type": self.operation_type,
            "log_level": self.log_level,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None,
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else None,
        }

    @classmethod
    async def get_logs_by_date_range(cls, start_date, end_date, **filters):
        """Return logs for the given date range and filters."""
        q = Q(created_at__range=[start_date, end_date])
        for key, value in filters.items():
            if value:
                if isinstance(value, str) and key not in ["status", "user_id", "response_time"]:
                    q &= Q(**{f"{key}__icontains": value})
                else:
                    q &= Q(**{key: value})
        return await cls.filter(q & Q(is_deleted=False)).order_by("-created_at")

    @classmethod
    async def get_logs_statistics(cls, days=7):
        """Return log statistics for the most recent `n` days in a single query."""
        import datetime

        today = app_today()
        start_date = today - datetime.timedelta(days=days - 1)
        start_dt = datetime.datetime.combine(start_date, datetime.time.min)
        end_dt = datetime.datetime.combine(today + datetime.timedelta(days=1), datetime.time.min)

        result = {(start_date + datetime.timedelta(days=i)).strftime("%Y-%m-%d"): 0 for i in range(days)}
        timestamps = await cls.filter(
            created_at__gte=start_dt,
            created_at__lt=end_dt,
            is_deleted=False,
        ).values_list("created_at", flat=True)

        for ts in timestamps:
            if not ts:
                continue
            date_key = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
            if date_key in result:
                result[date_key] += 1

        return result

    @classmethod
    async def batch_delete(cls, ids):
        """Soft-delete logs in batch."""
        return await cls.filter(id__in=ids, is_deleted=False).update(is_deleted=True)

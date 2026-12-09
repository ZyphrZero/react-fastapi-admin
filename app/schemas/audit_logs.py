from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class AuditLogExportRequest(BaseModel):
    request_id: str = Field(default="", max_length=64, description="请求追踪ID")
    username: str = Field(default="", max_length=64, description="操作人名称")
    user_uuid: str = Field(default="", max_length=64, description="操作人UID")
    module: str = Field(default="", max_length=64, description="功能模块（模糊匹配）")
    modules: str = Field(default="", max_length=500, description="多选功能模块，逗号分隔精确匹配")
    method: str = Field(default="", max_length=16, description="请求方法")
    path: str = Field(default="", max_length=255, description="请求路径")
    summary: str = Field(default="", max_length=128, description="接口描述")
    status: Optional[int] = Field(default=None, description="状态码")
    status_group: str = Field(default="", max_length=16, description="状态码分组（2xx/3xx/4xx/5xx/abnormal）")
    ip_address: str = Field(default="", max_length=64, description="IP地址")
    operation_type: str = Field(default="", max_length=32, description="操作类型")
    log_level: str = Field(default="", max_length=16, description="日志级别")
    keyword: str = Field(default="", max_length=128, description="综合关键词")
    min_response_time: Optional[int] = Field(default=None, ge=0, description="最小响应耗时(ms)")
    start_time: Optional[datetime] = Field(default=None, description="开始时间")
    end_time: Optional[datetime] = Field(default=None, description="结束时间")

    @field_validator(
        "request_id",
        "username",
        "user_uuid",
        "module",
        "modules",
        "method",
        "path",
        "summary",
        "status_group",
        "ip_address",
        "operation_type",
        "log_level",
        "keyword",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

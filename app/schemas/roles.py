from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BaseRole(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    desc: str = ""
    menu_paths: list[str] = Field(default_factory=list)
    api_ids: list[int] = Field(default_factory=list)
    users: Optional[list] = Field(default_factory=list)
    created_at: Optional[datetime]
    updated_at: Optional[datetime]


class RoleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=20, description="角色名称")
    desc: str = Field("", max_length=500, description="角色描述")
    menu_paths: list[str] = Field(default_factory=list, max_length=100, description="菜单权限路径")
    api_ids: list[int] = Field(default_factory=list, max_length=1000, description="API权限ID列表")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("角色名称不能为空")
        return cleaned


class RoleUpdate(BaseModel):
    id: int
    name: Optional[str] = Field(None, min_length=1, max_length=20, description="角色名称")
    desc: Optional[str] = Field(None, max_length=500, description="角色描述")
    menu_paths: Optional[list[str]] = Field(None, max_length=100, description="菜单权限路径")
    api_ids: Optional[list[int]] = Field(None, max_length=1000, description="API权限ID列表")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("角色名称不能为空")
        return cleaned

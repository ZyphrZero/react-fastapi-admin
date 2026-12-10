from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import MethodType


class BaseApi(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str = Field(..., max_length=100, description="API路径", json_schema_extra={"example": "/api/v1/user/list"})
    summary: str = Field("", max_length=500, description="API简介", json_schema_extra={"example": "查看用户列表"})
    method: MethodType = Field(..., description="API方法", json_schema_extra={"example": "GET"})
    tags: str = Field(..., max_length=100, description="API标签", json_schema_extra={"example": "User"})

    @field_validator("path", "summary", "tags", mode="before")
    @classmethod
    def strip_text_fields(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()


class ApiCreate(BaseApi):
    pass


class ApiUpdate(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., ge=1, description="API ID")
    path: Optional[str] = Field(default=None, max_length=100, description="API路径（只读，系统自动维护）")
    method: Optional[MethodType] = Field(default=None, description="API方法（只读，系统自动维护）")
    summary: str = Field(..., min_length=1, max_length=500, description="API简介")
    tags: str = Field(..., min_length=1, max_length=100, description="API标签")

    @field_validator("summary", "tags", mode="before")
    @classmethod
    def normalize_required_text(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()


class ApiBatchTagsUpdate(BaseModel):
    api_ids: list[int] = Field(..., min_length=1, max_length=1000, description="要调整模块的 API ID 列表")
    tags: str = Field(..., min_length=1, max_length=100, description="目标模块标签名称")

    @field_validator("tags", mode="before")
    @classmethod
    def normalize_tags(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()


class ApiTagRename(BaseModel):
    old_tag: str = Field(..., min_length=1, max_length=100, description="原模块标签名称")
    new_tag: str = Field(..., min_length=1, max_length=100, description="新模块标签名称")

    @field_validator("old_tag", "new_tag", mode="before")
    @classmethod
    def normalize_tag_names(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

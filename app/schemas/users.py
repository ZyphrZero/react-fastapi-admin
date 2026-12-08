from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class BaseUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: Optional[EmailStr] = None
    username: Optional[str] = None
    is_active: Optional[bool] = True
    is_superuser: Optional[bool] = False
    created_at: Optional[datetime]
    updated_at: Optional[datetime]
    last_login: Optional[datetime]
    roles: Optional[list] = Field(default_factory=list)


class UserOut(BaseModel):
    """User output model for API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr
    is_active: bool
    is_superuser: bool
    created_at: datetime
    updated_at: datetime
    last_login: Optional[datetime] = None


class UserCreate(BaseModel):
    email: Optional[EmailStr] = Field(None, description="邮箱")
    username: str = Field(description="用户名")
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")
    password: str = Field(description="密码")
    is_active: Optional[bool] = True
    is_superuser: Optional[bool] = False
    role_ids: Optional[List[int]] = Field(default_factory=list)

    def create_dict(self):
        """Return a payload for database creation, excluding `role_ids` and normalizing empty fields."""
        data = self.model_dump(exclude_unset=True, exclude={"role_ids"})
        # Convert empty strings to None to avoid database-constraint errors.
        for key, value in data.items():
            if isinstance(value, str) and value.strip() == "":
                data[key] = None
        return data


class UserUpdate(BaseModel):
    id: int
    username: Optional[str] = Field(None, description="用户名")
    email: Optional[EmailStr] = Field(None, description="邮箱")
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")
    password: Optional[str] = Field(None, description="密码")
    is_active: Optional[bool] = Field(None, description="是否激活")
    is_superuser: Optional[bool] = Field(None, description="是否是超级管理员")
    role_ids: Optional[List[int]] = Field(None, description="角色ids")

    def update_dict(self):
        """Return a payload for database updates, excluding `role_ids` and empty fields."""
        data = self.model_dump(exclude_unset=True, exclude={"id", "role_ids"})
        # Convert empty strings to None to avoid database-constraint errors.
        for key, value in data.items():
            if isinstance(value, str) and value.strip() == "":
                data[key] = None
        return data


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenPayload(BaseModel):
    id: int
    username: str
    email: str
    is_active: Optional[bool] = True
    is_superuser: bool
    role_ids: Optional[List[int]] = Field(default_factory=list)


class UpdatePassword(BaseModel):
    old_password: str = Field(description="旧密码")
    new_password: str = Field(description="新密码")


class ResetPasswordRequest(BaseModel):
    user_id: int = Field(description="用户ID")
    new_password: str = Field(description="新密码")


class ProfileUpdate(BaseModel):
    """User profile update model."""

    nickname: Optional[str] = Field(None, max_length=30, description="昵称")
    avatar: Optional[str] = Field(None, max_length=500, description="头像地址")
    email: Optional[EmailStr] = Field(None, description="邮箱")
    phone: Optional[str] = Field(None, max_length=11, description="手机号码")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        if v is not None and v != "":
            # Require an 11-digit number starting with 1 and a second digit between 3 and 9.
            if not v.isdigit() or len(v) != 11 or not v.startswith("1") or v[1] not in "3456789":
                raise ValueError("手机号码必须是11位数字，且格式正确")
        return v

    def update_dict(self):
        return self.model_dump(exclude_unset=True)

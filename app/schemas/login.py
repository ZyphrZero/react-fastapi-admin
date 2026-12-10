from pydantic import BaseModel, Field, field_validator


class CredentialsSchema(BaseModel):
    username: str = Field(..., min_length=1, max_length=64, description="用户名称", json_schema_extra={"example": "admin"})
    password: str = Field(..., min_length=1, max_length=128, description="密码", json_schema_extra={"example": "123456"})


class RegisterSchema(BaseModel):
    username: str = Field(..., max_length=64, description="用户名称", json_schema_extra={"example": "alice"})
    password: str = Field(..., min_length=1, max_length=128, description="密码", json_schema_extra={"example": "Demo@123"})
    nickname: str | None = Field(default=None, max_length=30, description="昵称", json_schema_extra={"example": "Alice"})

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("nickname", mode="before")
    @classmethod
    def normalize_nickname(cls, value: object) -> str | None:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None


class JWTOut(BaseModel):
    access_token: str
    refresh_token: str
    username: str
    token_type: str = "bearer"  # 令牌类型


class JWTRefreshOut(BaseModel):
    access_token: str
    refresh_token: str

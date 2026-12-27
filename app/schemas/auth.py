from typing import Any

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """注册请求：邮箱、用户名与密码。"""

    email: EmailStr = Field(description="邮箱（全局唯一）")
    username: str = Field(min_length=3, max_length=50, description="用户名（全局唯一，3-50 位）")
    password: str = Field(min_length=8, max_length=128, description="密码（8-128 位）")


class LoginRequest(BaseModel):
    """登录请求：支持用户名或邮箱 + 密码。"""

    account: str = Field(min_length=1, max_length=255, description="用户名或邮箱")
    password: str = Field(min_length=1, max_length=128, description="密码")


class RefreshRequest(BaseModel):
    """刷新令牌请求。"""

    refresh_token: str = Field(min_length=1, description="登录或刷新接口返回的刷新令牌")


class TokenPair(BaseModel):
    """登录/刷新成功后返回的令牌对。"""

    access_token: str = Field(
        description="访问令牌，放入请求头 Authorization: Bearer <access_token>"
    )
    refresh_token: str = Field(
        description="刷新令牌，用于调用 POST /api/v1/auth/refresh 换取新令牌"
    )
    token_type: str = Field(default="bearer", description="令牌类型，固定为 bearer")
    expires_in: int = Field(description="访问令牌有效期（秒）")
    refresh_expires_in: int = Field(description="刷新令牌有效期（秒）")


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(
        default=None,
        description="可选：同时注销的刷新令牌（需与访问令牌属于同一用户）",
    )


class SessionRead(BaseModel):
    """当前访问令牌解析后的声明信息（受保护接口返回）。"""

    sub: str = Field(description="用户标识")
    type: str = Field(description="令牌类型：access")
    jti: str = Field(description="令牌唯一 ID")
    iat: int = Field(description="签发时间（秒级时间戳）")
    exp: int = Field(description="过期时间（秒级时间戳）")
    claims: dict[str, Any] = Field(default_factory=dict, description="业务自定义声明")

from typing import Any

from pydantic import BaseModel, Field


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

from typing import Annotated, Any

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UnauthorizedError
from app.core.security import TOKEN_TYPE_ACCESS, decode_token
from app.db.session import get_db
from app.models.user import User
from app.repositories.user import UserRepository
from app.services.auth import AuthService
from app.services.user import UserService

DbSession = Annotated[AsyncSession, Depends(get_db)]

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Bearer 访问令牌（由 app.core.security.create_access_token 签发）",
)


def get_bearer_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> str:
    """从 Authorization: Bearer <token> 请求头中取出访问令牌。"""
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Missing bearer token")
    return credentials.credentials


def get_token_payload(token: Annotated[str, Depends(get_bearer_token)]) -> dict[str, Any]:
    """校验访问令牌（含吊销名单检查）并返回 payload；失败抛出 401 业务异常。"""
    return decode_token(token, expected_type=TOKEN_TYPE_ACCESS)


BearerToken = Annotated[str, Depends(get_bearer_token)]
TokenPayload = Annotated[dict[str, Any], Depends(get_token_payload)]


def get_user_repository(db: DbSession) -> UserRepository:
    return UserRepository(db)


def get_user_service(repo: Annotated[UserRepository, Depends(get_user_repository)]) -> UserService:
    return UserService(repo)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_auth_service(
    repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> AuthService:
    return AuthService(repo)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_user(payload: TokenPayload, service: AuthServiceDep) -> User:
    """当前登录用户依赖：校验访问令牌后按 sub 加载用户（不存在/已删除返回 401，已停用返回 403）。"""
    return await service.get_user_by_subject(payload["sub"])


CurrentUser = Annotated[User, Depends(get_current_user)]

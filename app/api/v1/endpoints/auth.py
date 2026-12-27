from fastapi import APIRouter, Response, status

from app.api.deps import AuthServiceDep, BearerToken, CurrentUser, TokenPayload
from app.core.exceptions import AppError
from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_REFRESH,
    decode_token,
    revoke_token,
)
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    SessionRead,
    TokenPair,
)
from app.schemas.user import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

_STANDARD_CLAIMS = {"sub", "type", "jti", "iat", "exp", "nbf", "iss", "aud"}


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="用户注册",
)
async def register(payload: RegisterRequest, service: AuthServiceDep) -> User:
    return await service.register(payload)


@router.post("/login", response_model=TokenPair, summary="用户登录（用户名或邮箱 + 密码）")
async def login(payload: LoginRequest, service: AuthServiceDep) -> TokenPair:
    return await service.login(payload)


@router.post(
    "/refresh", response_model=TokenPair, summary="刷新令牌：换取新令牌对（旧刷新令牌立即失效）"
)
async def refresh(payload: RefreshRequest, service: AuthServiceDep) -> TokenPair:
    return await service.refresh(payload.refresh_token)


@router.get("/me", response_model=UserRead, summary="当前登录用户信息")
async def read_current_user(user: CurrentUser) -> User:
    return user


@router.get("/session", response_model=SessionRead, summary="当前令牌信息（受保护接口示例）")
async def read_session(payload: TokenPayload) -> SessionRead:
    return SessionRead(
        sub=payload["sub"],
        type=payload["type"],
        jti=payload["jti"],
        iat=payload["iat"],
        exp=payload["exp"],
        claims={key: value for key, value in payload.items() if key not in _STANDARD_CLAIMS},
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="退出登录：吊销当前访问令牌（可选同时吊销刷新令牌）",
)
async def logout(token: BearerToken, body: LogoutRequest | None = None) -> Response:
    # 注销接口是幂等的：已吊销的访问令牌再次调用仍返回 204
    payload = decode_token(token, expected_type=TOKEN_TYPE_ACCESS, check_revoked=False)
    revoke_token(token, expected_type=TOKEN_TYPE_ACCESS)

    if body is not None and body.refresh_token:
        try:
            refresh_payload = decode_token(
                body.refresh_token,
                expected_type=TOKEN_TYPE_REFRESH,
                check_revoked=False,
            )
        except AppError:
            # 刷新令牌无效或已过期：无需吊销，忽略即可
            refresh_payload = None
        # 只允许注销与访问令牌属于同一用户的刷新令牌
        if refresh_payload is not None and refresh_payload["sub"] == payload["sub"]:
            revoke_token(body.refresh_token, expected_type=TOKEN_TYPE_REFRESH)

    return Response(status_code=status.HTTP_204_NO_CONTENT)

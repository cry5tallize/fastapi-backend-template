from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, InvalidCredentialsError, TokenInvalidError
from app.core.security import (
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    revoke_token,
    verify_password,
)
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenPair
from app.schemas.user import UserCreate
from app.services.user import UserService


class AuthService:
    """认证业务：注册、登录、刷新令牌与当前用户解析。"""

    def __init__(self, repo: UserRepository) -> None:
        self.repo = repo
        # 注册复用用户服务的唯一性校验与密码哈希逻辑
        self._users = UserService(repo)

    async def register(self, data: RegisterRequest) -> User:
        """注册新用户：校验邮箱/用户名唯一后创建（密码仅以哈希入库）。"""
        return await self._users.create_user(
            UserCreate(email=data.email, username=data.username, password=data.password)
        )

    async def login(self, data: LoginRequest) -> TokenPair:
        """账号密码登录：校验通过后签发访问令牌与刷新令牌。"""
        user = await self._find_by_account(data.account)
        if user is None or not verify_password(data.password, user.hashed_password):
            # 账号不存在与密码错误返回同一错误，避免泄露账号是否已注册
            raise InvalidCredentialsError("Incorrect account or password")
        self._ensure_active(user)
        return self._issue_token_pair(user)

    async def refresh(self, refresh_token: str) -> TokenPair:
        """用刷新令牌换取新的令牌对；旧刷新令牌立即吊销（令牌轮换，防止重放）。"""
        payload = decode_token(refresh_token, expected_type=TOKEN_TYPE_REFRESH)
        user = await self.get_user_by_subject(payload["sub"])
        tokens = self._issue_token_pair(user)
        revoke_token(refresh_token, expected_type=TOKEN_TYPE_REFRESH)
        return tokens

    async def get_user_by_subject(self, subject: str) -> User:
        """按令牌中的 sub（用户 ID 字符串）加载当前用户，并校验账号状态。"""
        try:
            user_id = int(subject)
        except (TypeError, ValueError) as exc:
            raise TokenInvalidError("Invalid token subject") from exc
        user = await self.repo.get(user_id)
        if user is None:
            raise TokenInvalidError("User not found")
        self._ensure_active(user)
        return user

    async def _find_by_account(self, account: str) -> User | None:
        account = account.strip()
        # 先按邮箱查询，未命中再按用户名查询
        user = await self.repo.get_by_email(account)
        if user is None:
            user = await self.repo.get_by_username(account)
        return user

    @staticmethod
    def _ensure_active(user: User) -> None:
        if not user.is_active:
            raise ForbiddenError("User is inactive")

    @staticmethod
    def _issue_token_pair(user: User) -> TokenPair:
        jwt_settings = get_settings().security.jwt
        subject = str(user.id)
        return TokenPair(
            access_token=create_access_token(subject, {"username": user.username}),
            refresh_token=create_refresh_token(subject),
            expires_in=jwt_settings.access_token_expire_minutes * 60,
            refresh_expires_in=jwt_settings.refresh_token_expire_days * 24 * 60 * 60,
        )

from app.core.exceptions import ConflictError, NotFoundError
from app.core.security import hash_password
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserCreate, UserUpdate


class UserService:
    """业务逻辑层：编排数据访问、执行校验与业务规则。"""

    def __init__(self, repo: UserRepository) -> None:
        self.repo = repo

    async def list_users(self, *, offset: int = 0, limit: int = 20) -> list[User]:
        return await self.repo.list(offset=offset, limit=limit)

    async def get_user(self, user_id: int) -> User:
        user = await self.repo.get(user_id)
        if user is None:
            raise NotFoundError(f"User {user_id} not found")
        return user

    async def create_user(self, data: UserCreate) -> User:
        await self._ensure_unique(email=data.email, username=data.username)
        return await self.repo.create(
            email=data.email,
            username=data.username,
            hashed_password=hash_password(data.password),
        )

    async def update_user(self, user_id: int, data: UserUpdate) -> User:
        user = await self.get_user(user_id)
        values = data.model_dump(exclude_unset=True)

        email = values.get("email", user.email)
        username = values.get("username", user.username)
        await self._ensure_unique(email=email, username=username, exclude_id=user.id)

        password = values.pop("password", None)
        if password:
            values["hashed_password"] = hash_password(password)

        return await self.repo.update(user, values)

    async def delete_user(self, user_id: int) -> None:
        user = await self.get_user(user_id)
        await self.repo.delete(user)

    async def _ensure_unique(
        self,
        *,
        email: str,
        username: str,
        exclude_id: int | None = None,
    ) -> None:
        # 软删除的记录仍占用唯一索引（email / username），因此唯一性校验包含已删除记录
        existing_email = await self.repo.get_by_email(email, include_deleted=True)
        if existing_email is not None and existing_email.id != exclude_id:
            raise ConflictError("Email already registered")
        existing_username = await self.repo.get_by_username(username, include_deleted=True)
        if existing_username is not None and existing_username.id != exclude_id:
            raise ConflictError("Username already taken")

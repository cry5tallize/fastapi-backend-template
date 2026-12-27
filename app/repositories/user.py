from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    """数据访问层：只负责对 User 表的增删改查，不包含业务规则。

    默认只查询未软删除的记录；唯一性校验等场景可传 include_deleted=True。
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, user_id: int) -> User | None:
        stmt = select(User).where(User.id == user_id, User.not_deleted())
        return await self.db.scalar(stmt)

    async def get_by_email(self, email: str, *, include_deleted: bool = False) -> User | None:
        stmt = select(User).where(User.email == email)
        if not include_deleted:
            stmt = stmt.where(User.not_deleted())
        return await self.db.scalar(stmt)

    async def get_by_username(self, username: str, *, include_deleted: bool = False) -> User | None:
        stmt = select(User).where(User.username == username)
        if not include_deleted:
            stmt = stmt.where(User.not_deleted())
        return await self.db.scalar(stmt)

    async def list(self, *, offset: int = 0, limit: int = 20) -> list[User]:
        stmt = select(User).where(User.not_deleted()).order_by(User.id).offset(offset).limit(limit)
        result = await self.db.scalars(stmt)
        return list(result.all())

    async def create(self, **values: Any) -> User:
        user = User(**values)
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def update(self, user: User, values: dict[str, Any]) -> User:
        for field, value in values.items():
            setattr(user, field, value)
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def delete(self, user: User) -> None:
        """软删除：仅把 deleted_at 设置为当前毫秒时间戳，记录仍保留在库中。"""
        user.soft_delete()
        await self.db.commit()
        await self.db.refresh(user)

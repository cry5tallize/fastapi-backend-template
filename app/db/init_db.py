import app.models  # noqa: F401  确保所有 ORM 模型已注册到 Base.metadata
from app.db.base import Base
from app.db.session import engine


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

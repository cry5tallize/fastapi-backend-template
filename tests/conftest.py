import os
from collections.abc import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

# 测试期间关闭文件日志与 OpenAPI 导出、数据库使用内存模式，避免在项目目录生成
# logs/、swagger.yml、data/；必须在导入 app.main 之前设置
os.environ.setdefault("APP_LOGGING__FILE__ENABLED", "false")
os.environ.setdefault("APP_OPENAPI__EXPORT__ENABLED", "false")
os.environ.setdefault("APP_DATABASE__SQLITE__PATH", ":memory:")

import app.models  # noqa: E402, F401  确保模型注册到 Base.metadata
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402

SessionFactory = async_sessionmaker[AsyncSession]


@pytest_asyncio.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    """独立的内存 SQLite 引擎，每个测试创建一次并在结束后释放。"""
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(db_engine: AsyncEngine) -> SessionFactory:
    """与 client 共用同一个测试数据库，便于在测试中直接断言落库结果。"""
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def client(session_factory: SessionFactory) -> AsyncIterator[AsyncClient]:
    """通过依赖覆盖让应用使用测试数据库会话。"""

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()

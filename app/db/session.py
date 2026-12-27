from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import DatabaseSettings, Settings, get_settings


def create_db_engine(db_settings: DatabaseSettings) -> AsyncEngine:
    """按驱动创建异步引擎：SQLite 仅需关闭线程检查，PostgreSQL 启用连接池参数。"""
    kwargs: dict[str, Any] = {"echo": db_settings.echo, "pool_pre_ping": True}

    if db_settings.is_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False}
        sqlite_file = db_settings.sqlite_file
        if sqlite_file is not None:
            sqlite_file.parent.mkdir(parents=True, exist_ok=True)
    else:
        kwargs.update(
            pool_size=db_settings.pool_size,
            max_overflow=db_settings.max_overflow,
            pool_timeout=db_settings.pool_timeout,
            pool_recycle=db_settings.pool_recycle,
        )
        if db_settings.postgres.ssl:
            kwargs["connect_args"] = {"ssl": True}

    return create_async_engine(db_settings.url, **kwargs)


settings: Settings = get_settings()

engine = create_db_engine(settings.database)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖：为每个请求提供一个独立的数据库会话。"""
    async with SessionLocal() as session:
        yield session

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.db.init_db import init_db

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "Starting %s (env=%s, debug=%s) with database %s",
        settings.app_name,
        settings.env,
        settings.debug,
        settings.database.safe_url,
    )
    # 应用启动时初始化数据库表；生产环境建议改用 Alembic 迁移
    await init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    # 配置日志（控制台 + 文件双写），需在应用创建阶段完成以便捕获启动日志
    setup_logging(settings.logging)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    register_exception_handlers(app)

    return app


app = create_app()

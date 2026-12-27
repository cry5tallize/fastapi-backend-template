from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.openapi import setup_openapi
from app.db.init_db import init_db

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "Starting {} (env={}, debug={}) with database {}",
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
        # 关闭内置 Swagger UI 与 ReDoc，文档 UI 统一由 scalar-fastapi 提供
        docs_url=None,
        redoc_url=None,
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
    # 注册 Scalar 文档 UI，并按配置导出 OpenAPI 文档（默认 swagger.yml）
    setup_openapi(app, settings.openapi)

    return app


app = create_app()

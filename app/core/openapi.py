import json
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI
from scalar_fastapi import add_scalar_reference

from app.core.config import OpenAPIExportSettings, OpenAPISettings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _dump_schema(schema: dict[str, Any], suffix: str) -> tuple[str, str]:
    """按文件后缀序列化 OpenAPI schema：.json 输出 JSON，其余输出 YAML。"""
    if suffix.lower() == ".json":
        return json.dumps(schema, ensure_ascii=False, indent=2) + "\n", "json"
    return yaml.safe_dump(schema, allow_unicode=True, sort_keys=False), "yaml"


def export_openapi(app: FastAPI, settings: OpenAPIExportSettings) -> Path:
    """把当前应用的 OpenAPI 文档导出到配置文件指定的路径。"""
    schema = app.openapi()
    path = settings.file_path
    path.parent.mkdir(parents=True, exist_ok=True)
    content, format_name = _dump_schema(schema, path.suffix)
    path.write_text(content, encoding="utf-8")
    logger.info("OpenAPI schema exported to {} ({})", path, format_name)
    return path


def setup_openapi(app: FastAPI, settings: OpenAPISettings) -> None:
    """注册 Scalar API 文档 UI，并按配置导出 OpenAPI 文档。

    FastAPI 内置的 /docs（Swagger UI）与 /redoc 已在 create_app 中关闭，
    由 scalar-fastapi 提供统一的在线文档界面。
    """
    if settings.ui.enabled:
        ui = settings.ui
        add_scalar_reference(
            app,
            route=ui.path,
            title=ui.title or app.title,
            theme=ui.theme,
            layout=ui.layout,
            dark_mode=ui.dark_mode,
            show_sidebar=ui.show_sidebar,
            default_open_all_tags=ui.default_open_all_tags,
        )
        logger.info("Scalar API docs UI enabled at {}", ui.path)
    else:
        logger.info("Scalar API docs UI disabled by config (openapi.ui.enabled=false)")

    if settings.export.enabled:
        export_openapi(app, settings.export)

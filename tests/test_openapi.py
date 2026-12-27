import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from app.core.config import (
    BASE_DIR,
    OpenAPIExportSettings,
    OpenAPIUISettings,
    Settings,
    reload_settings,
)


@pytest.fixture(autouse=True)
def clean_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("APP_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture
def build_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., object]]:
    """按环境变量覆盖配置后重新创建应用；结束后恢复测试基线配置。"""

    def _build(**env: str) -> object:
        monkeypatch.setenv("APP_LOGGING__FILE__ENABLED", "false")
        monkeypatch.setenv("APP_OPENAPI__EXPORT__ENABLED", "false")
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        reload_settings()
        from app.main import create_app

        return create_app()

    yield _build

    monkeypatch.setenv("APP_LOGGING__FILE__ENABLED", "false")
    monkeypatch.setenv("APP_OPENAPI__EXPORT__ENABLED", "false")
    monkeypatch.delenv("APP_OPENAPI__UI__ENABLED", raising=False)
    monkeypatch.delenv("APP_OPENAPI__EXPORT__PATH", raising=False)
    reload_settings()


def test_default_yaml_openapi_config() -> None:
    settings = Settings()

    assert settings.openapi.ui.enabled is True
    assert settings.openapi.ui.path == "/scalar"
    assert settings.openapi.ui.title == "FastAPI Demo"
    assert settings.openapi.ui.theme == "default"
    assert settings.openapi.ui.layout == "modern"
    assert settings.openapi.ui.dark_mode is False
    assert settings.openapi.ui.show_sidebar is True
    assert settings.openapi.export.enabled is True
    assert settings.openapi.export.path == "swagger.yml"
    assert settings.openapi.export.file_path == (BASE_DIR / "swagger.yml").resolve()
    assert settings.openapi.export.format == "yaml"


def test_export_format_is_inferred_from_suffix() -> None:
    assert OpenAPIExportSettings(path="openapi.yaml").format == "yaml"
    assert OpenAPIExportSettings(path="swagger.yml").format == "yaml"
    assert OpenAPIExportSettings(path="openapi.json").format == "json"
    assert OpenAPIExportSettings(path="openapi.YML").format == "yaml"


def test_ui_path_is_normalized() -> None:
    assert OpenAPIUISettings(path="docs").path == "/docs"
    assert OpenAPIUISettings(path="/api-docs").path == "/api-docs"


def test_prod_profile_disables_docs_ui_and_export(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")

    settings = Settings()

    assert settings.openapi.ui.enabled is False
    assert settings.openapi.export.enabled is False


async def test_scalar_ui_enabled_by_default_and_builtin_docs_removed(client: AsyncClient) -> None:
    response = await client.get("/scalar")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "FastAPI Demo" in response.text
    assert "Scalar" in response.text
    assert "/openapi.json" in response.text

    # 内置的 Swagger UI 与 ReDoc 已关闭，由 Scalar 接管
    for path in ("/docs", "/redoc"):
        assert (await client.get(path)).status_code == 404

    openapi_response = await client.get("/openapi.json")
    assert openapi_response.status_code == 200
    assert openapi_response.json()["info"]["title"] == "FastAPI Demo"


async def test_scalar_ui_can_be_disabled_by_config(
    build_app: Callable[..., object],
) -> None:
    app = build_app(APP_OPENAPI__UI__ENABLED="false")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        assert (await ac.get("/scalar")).status_code == 404
        assert (await ac.get("/docs")).status_code == 404
        assert (await ac.get("/redoc")).status_code == 404
        # UI 关闭后 OpenAPI JSON 仍保留，可供外部工具或文档导出使用
        assert (await ac.get("/openapi.json")).status_code == 200


async def test_scalar_ui_path_is_configurable(build_app: Callable[..., object]) -> None:
    app = build_app(APP_OPENAPI__UI__PATH="/api-docs")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        assert (await ac.get("/api-docs")).status_code == 200
        assert (await ac.get("/scalar")).status_code == 404


async def test_export_writes_swagger_yaml_on_app_creation(
    build_app: Callable[..., object], tmp_path: Path
) -> None:
    yaml_file = tmp_path / "nested" / "swagger.yml"
    build_app(
        APP_OPENAPI__EXPORT__ENABLED="true",
        APP_OPENAPI__EXPORT__PATH=str(yaml_file),
    )

    assert yaml_file.is_file()
    schema = yaml.safe_load(yaml_file.read_text(encoding="utf-8"))
    assert schema["openapi"].startswith("3.")
    assert schema["info"]["title"] == "FastAPI Demo"
    assert "/api/v1/health" in schema["paths"]
    assert "/api/v1/users" in schema["paths"]
    assert "/api/v1/users/{user_id}" in schema["paths"]
    # 文档 UI 路由不进入 OpenAPI schema
    assert "/scalar" not in schema["paths"]
    assert "/docs" not in schema["paths"]


async def test_export_writes_openapi_json_when_suffix_is_json(
    build_app: Callable[..., object], tmp_path: Path
) -> None:
    json_file = tmp_path / "openapi.json"
    build_app(
        APP_OPENAPI__EXPORT__ENABLED="true",
        APP_OPENAPI__EXPORT__PATH=str(json_file),
        APP_OPENAPI__UI__ENABLED="false",
    )

    assert json_file.is_file()
    schema = json.loads(json_file.read_text(encoding="utf-8"))
    assert schema["openapi"].startswith("3.")
    assert "/api/v1/users" in schema["paths"]


async def test_export_disabled_does_not_create_file(
    build_app: Callable[..., object], tmp_path: Path
) -> None:
    target = tmp_path / "should-not-exist.yml"
    build_app(
        APP_OPENAPI__EXPORT__ENABLED="false",
        APP_OPENAPI__EXPORT__PATH=str(target),
    )

    assert not target.exists()

import os
from pathlib import Path

import pytest

from app.core.config import (
    DatabaseSettings,
    Settings,
    SQLiteSettings,
    dump_settings,
    get_settings,
    reload_settings,
    resolve_config_files,
)
from app.db.session import create_db_engine


@pytest.fixture(autouse=True)
def clean_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("APP_"):
            monkeypatch.delenv(key, raising=False)


def test_default_yaml_config_uses_sqlite_and_dev_profile() -> None:
    settings = Settings()

    assert settings.database.driver == "sqlite"
    assert settings.database.is_sqlite
    assert settings.database.url.drivername == "sqlite+aiosqlite"
    assert settings.database.url.database is not None
    assert settings.database.url.database.endswith("data/fastapi-demo.db")
    # config.dev.yaml 覆盖了基础配置
    assert settings.debug is True
    assert settings.app_name == "FastAPI Demo"


def test_config_files_include_base_and_env_profile() -> None:
    files = resolve_config_files()

    assert [f.name for f in files] == ["config.yaml", "config.dev.yaml"]


def test_prod_profile_switches_to_postgres_and_env_overrides_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("APP_DATABASE__POSTGRES__PASSWORD", "sup3r@secret")

    settings = Settings()

    assert settings.database.driver == "postgres"
    assert not settings.database.is_sqlite
    url = settings.database.url
    assert url.drivername == "postgresql+asyncpg"
    assert url.host == "localhost"
    assert url.port == 5432
    assert url.database == "fastapi_demo"
    assert url.password == "sup3r@secret"
    assert "sup3r@secret" not in settings.database.safe_url
    assert "***" in settings.database.safe_url
    assert settings.debug is False
    assert settings.cors_origins == ["https://example.com"]


def test_env_overrides_yaml_and_dotenv_with_env_highest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # .env 位于当前工作目录，测试时切换到临时目录，避免影响项目根目录
    (tmp_path / ".env").write_text(
        "APP_DEBUG=false\nAPP_LOGGING__LEVEL=ERROR\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    # 只有 .env 时：.env 覆盖 config.dev.yaml 的 debug: true / level: DEBUG
    from_dotenv = Settings()
    assert from_dotenv.debug is False
    assert from_dotenv.logging.level == "ERROR"
    assert from_dotenv.database.driver == "sqlite"  # 其余字段仍来自 YAML

    # 同时存在真实环境变量时：环境变量优先于 .env
    monkeypatch.setenv("APP_LOGGING__LEVEL", "WARNING")
    monkeypatch.setenv("APP_DEBUG", "true")
    mixed = Settings()
    assert mixed.logging.level == "WARNING"
    assert mixed.debug is True
    assert mixed.database.driver == "sqlite"


def test_env_overrides_yaml_partially(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("APP_LOGGING__LEVEL", "WARNING")
    monkeypatch.setenv("APP_DATABASE__DRIVER", "postgres")
    monkeypatch.setenv("APP_DATABASE__POSTGRES__HOST", "db.internal")
    monkeypatch.setenv("APP_CORS_ORIGINS", '["https://a.com"]')

    settings = Settings()

    assert settings.debug is False  # 覆盖 config.dev.yaml 的 debug: true
    assert settings.logging.level == "WARNING"
    assert settings.database.driver == "postgres"
    assert settings.database.postgres.host == "db.internal"
    # 未覆盖的嵌套字段保留 YAML 值
    assert settings.database.postgres.port == 5432
    assert settings.database.postgres.name == "fastapi_demo"
    assert settings.cors_origins == ["https://a.com"]


def test_custom_yaml_file_deep_merges_with_base(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    custom = tmp_path / "custom.yaml"
    custom.write_text(
        "database:\n  driver: postgres\n  postgres:\n    host: db.internal\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_CONFIG_FILE", str(custom))
    monkeypatch.setenv("APP_DATABASE__POSTGRES__PASSWORD", "from-env")

    settings = Settings()

    assert settings.database.driver == "postgres"
    assert settings.database.postgres.host == "db.internal"
    # 未在 custom.yaml 中出现的字段保留基础配置
    assert settings.database.postgres.port == 5432
    assert settings.database.postgres.name == "fastapi_demo"
    assert settings.database.postgres.password.get_secret_value() == "from-env"


def test_missing_custom_config_file_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_CONFIG_FILE", "config/not-exists.yaml")

    with pytest.raises(FileNotFoundError):
        resolve_config_files()


def test_sqlite_memory_database() -> None:
    db = DatabaseSettings(driver="sqlite", sqlite=SQLiteSettings(path=":memory:"))

    assert db.sqlite_file is None
    assert db.url.drivername == "sqlite+aiosqlite"
    assert db.url.database == ":memory:"


async def test_create_db_engine_for_sqlite_creates_parent_dir(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "demo.db"
    db = DatabaseSettings(driver="sqlite", sqlite=SQLiteSettings(path=str(db_file)))

    engine = create_db_engine(db)
    try:
        assert engine.dialect.name == "sqlite"
        assert db_file.parent.is_dir()
    finally:
        await engine.dispose()


async def test_create_db_engine_for_postgres_uses_pool_settings() -> None:
    db = DatabaseSettings(
        driver="postgres",
        pool_size=7,
        max_overflow=3,
        postgres={"host": "db.internal", "password": "p@ss"},
    )

    engine = create_db_engine(db)
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.url.drivername == "postgresql+asyncpg"
        assert engine.pool.size() == 7
    finally:
        await engine.dispose()


def test_dump_settings_masks_password() -> None:
    settings = Settings()
    data = dump_settings(settings)

    assert data["database"]["postgres"]["password"] == "***"
    assert data["database"]["url"].startswith("sqlite+aiosqlite:///")


def test_reload_settings_returns_cached_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    first = get_settings()
    assert get_settings() is first

    monkeypatch.setenv("APP_ENV", "prod")
    reloaded = reload_settings()
    try:
        assert reloaded.database.driver == "postgres"
        assert reloaded is not first
    finally:
        # 避免污染其他测试使用的全局缓存
        monkeypatch.delenv("APP_ENV", raising=False)
        reload_settings()

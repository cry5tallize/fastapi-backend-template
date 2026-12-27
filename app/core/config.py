import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)
from sqlalchemy.engine import URL, make_url

BASE_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = BASE_DIR / "config"


class SQLiteSettings(BaseModel):
    # 相对路径基于项目根目录；":memory:" 表示内存数据库
    path: str = "data/fastapi-demo.db"


class PostgresSettings(BaseModel):
    host: str = "localhost"
    port: int = 5432
    user: str = "postgres"
    password: SecretStr = SecretStr("postgres")
    name: str = "fastapi_demo"
    ssl: bool = False


class DatabaseSettings(BaseModel):
    driver: Literal["sqlite", "postgres"] = "sqlite"
    echo: bool = False
    # 以下连接池参数仅对 postgres 生效
    pool_size: int = 5
    max_overflow: int = 10
    pool_timeout: int = 30
    pool_recycle: int = 1800

    sqlite: SQLiteSettings = Field(default_factory=SQLiteSettings)
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)

    @property
    def is_sqlite(self) -> bool:
        return self.driver == "sqlite"

    @property
    def sqlite_file(self) -> Path | None:
        """SQLite 数据库文件绝对路径；内存数据库或非 SQLite 驱动返回 None。"""
        if not self.is_sqlite or self.sqlite.path == ":memory:":
            return None
        path = Path(self.sqlite.path)
        if not path.is_absolute():
            path = BASE_DIR / path
        return path.resolve()

    @property
    def url(self) -> URL:
        """根据 driver 动态拼装异步数据库连接串，密码等特殊字符由 SQLAlchemy 负责转义。"""
        if self.is_sqlite:
            if self.sqlite.path == ":memory:":
                return make_url("sqlite+aiosqlite:///:memory:")
            assert self.sqlite_file is not None
            return make_url(f"sqlite+aiosqlite:///{self.sqlite_file.as_posix()}")

        pg = self.postgres
        return URL.create(
            "postgresql+asyncpg",
            username=pg.user,
            password=pg.password.get_secret_value(),
            host=pg.host,
            port=pg.port,
            database=pg.name,
        )

    @property
    def safe_url(self) -> str:
        """隐藏密码后的连接串，可用于日志输出。"""
        return self.url.render_as_string(hide_password=True)


class ConsoleLoggingSettings(BaseModel):
    enabled: bool = True
    # 仅在终端（TTY）环境下生效，重定向到文件或管道时自动关闭颜色
    colored: bool = True


class FileLoggingSettings(BaseModel):
    enabled: bool = True
    # 相对路径基于项目根目录
    path: str = "logs/app.log"
    # 单文件最大字节数，超过后轮转；0 表示不按大小轮转
    max_bytes: int = 10 * 1024 * 1024
    # 保留的历史日志文件数量（loguru retention）
    backup_count: int = 5
    encoding: str = "utf-8"

    @property
    def file_path(self) -> Path:
        path = Path(self.path).expanduser()
        if not path.is_absolute():
            path = BASE_DIR / path
        return path.resolve()


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class LoggingSettings(BaseModel):
    level: LogLevel = "INFO"
    # 按日志器名称单独覆盖级别，例如 {"aiosqlite": "WARNING"}
    loggers: dict[str, LogLevel] = Field(default_factory=dict)
    # loguru 格式模板，支持 {time} {level} {name} {message} 以及 <green> 等颜色标签
    format: str = (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level:<8}</level> | "
        "<cyan>{name}</cyan> | <level>{message}</level>"
    )
    console: ConsoleLoggingSettings = Field(default_factory=ConsoleLoggingSettings)
    file: FileLoggingSettings = Field(default_factory=FileLoggingSettings)

    @field_validator("level", mode="before")
    @classmethod
    def _upper_level(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value

    @field_validator("loggers", mode="before")
    @classmethod
    def _upper_logger_levels(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {
                str(name): level.upper() if isinstance(level, str) else level
                for name, level in value.items()
            }
        return value


class CacheSettings(BaseModel):
    """本地缓存（cachebox）配置：可选 JSON 文件持久化，重启后自动恢复未过期的条目。"""

    # 是否持久化到本地 JSON 文件；false 时仅进程内内存缓存
    persist: bool = True
    # 相对路径基于项目根目录
    path: str = "data/cache.json"
    # 最大条目数，超出后淘汰最早插入的条目
    maxsize: int = Field(default=10_000, ge=1)
    # 默认过期时间（秒）；None 表示默认不过期（仅受 maxsize 限制）
    default_ttl: float | None = Field(default=None, gt=0)
    # 每次写操作后立即落盘；false 时仅在 flush() / close() 时写盘
    auto_persist: bool = True

    @property
    def file_path(self) -> Path:
        path = Path(self.path).expanduser()
        if not path.is_absolute():
            path = BASE_DIR / path
        return path.resolve()


JWTAlgorithm = Literal["HS256", "HS384", "HS512"]


# 默认占位密钥，长度 >= 64 字节以满足 HS512 的推荐密钥长度；生产环境必须通过环境变量覆盖
_DEFAULT_JWT_SECRET = "change-me-in-production-0123456789abcdef0123456789abcdef"


class JWTSettings(BaseModel):
    secret_key: SecretStr = SecretStr(_DEFAULT_JWT_SECRET)
    # 仅支持 HMAC 系列算法（单密钥签发与校验）；生产环境请通过环境变量注入 secret_key
    algorithm: JWTAlgorithm = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    issuer: str | None = "fastapi-demo"


class CryptoSettings(BaseModel):
    # 对称加密（AES-256-GCM）密钥，任意字符串会经 SHA-256 派生为 32 字节密钥
    secret_key: SecretStr = SecretStr(_DEFAULT_JWT_SECRET)


class SecuritySettings(BaseModel):
    jwt: JWTSettings = Field(default_factory=JWTSettings)
    crypto: CryptoSettings = Field(default_factory=CryptoSettings)


class OpenAPIUISettings(BaseModel):
    # 是否开启在线接口文档 UI（基于 scalar-fastapi）
    enabled: bool = True
    # 文档 UI 访问路径
    path: str = "/scalar"
    # 浏览器标签页标题；为空时使用 app_name
    title: str | None = None
    # Scalar 主题：default | moon | purple | kepler | saturn | mars | ...
    theme: str = "default"
    layout: Literal["modern", "classic"] = "modern"
    dark_mode: bool = False
    show_sidebar: bool = True
    default_open_all_tags: bool = False

    @field_validator("path")
    @classmethod
    def _normalize_path(cls, value: str) -> str:
        value = value.strip()
        return value if value.startswith("/") else f"/{value}"


class OpenAPIExportSettings(BaseModel):
    # 应用创建时是否自动导出 OpenAPI 文档
    enabled: bool = True
    # 导出路径：相对路径基于项目根目录；.json 后缀输出 JSON，其余输出 YAML
    path: str = "swagger.yml"

    @property
    def file_path(self) -> Path:
        path = Path(self.path).expanduser()
        if not path.is_absolute():
            path = BASE_DIR / path
        return path.resolve()

    @property
    def format(self) -> Literal["yaml", "json"]:
        return "json" if self.file_path.suffix.lower() == ".json" else "yaml"


class OpenAPISettings(BaseModel):
    ui: OpenAPIUISettings = Field(default_factory=OpenAPIUISettings)
    export: OpenAPIExportSettings = Field(default_factory=OpenAPIExportSettings)


def resolve_config_files() -> list[Path]:
    """返回需要加载的 YAML 配置文件列表，后面的文件通过深度合并覆盖前面的文件。

    - config/config.yaml：基础配置，必须存在
    - config/config.<APP_ENV>.yaml：环境配置（默认 APP_ENV=dev），存在时加载
    - APP_CONFIG_FILE 指定的文件：存在时追加加载，优先级高于环境配置
    """
    base_file = CONFIG_DIR / "config.yaml"
    if not base_file.is_file():
        raise FileNotFoundError(f"Base config file not found: {base_file}")

    files = [base_file]

    env = os.getenv("APP_ENV", "dev").strip() or "dev"
    env_file = CONFIG_DIR / f"config.{env}.yaml"
    if env_file.is_file():
        files.append(env_file)

    custom_file = os.getenv("APP_CONFIG_FILE", "").strip()
    if custom_file:
        path = Path(custom_file)
        if not path.is_absolute():
            path = BASE_DIR / path
        if not path.is_file():
            raise FileNotFoundError(f"Config file not found: {path}")
        files.append(path)

    return files


class Settings(BaseSettings):
    """应用配置：YAML 管理默认值，环境变量（APP_ 前缀、__ 分隔嵌套）可覆盖任意字段。"""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_nested_delimiter="__",
        # 可选：项目根目录存在 .env 时加载，优先级低于真实环境变量、高于 YAML
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "dev"
    app_name: str = "FastAPI Demo"
    app_version: str = "0.1.0"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["*"]
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    cache: CacheSettings = Field(default_factory=CacheSettings)
    openapi: OpenAPISettings = Field(default_factory=OpenAPISettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # 优先级从高到低：显式传参 > 环境变量 > .env 文件 > YAML 配置文件 > secrets 文件
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(
                settings_cls,
                yaml_file=resolve_config_files(),
                yaml_file_encoding="utf-8",
                deep_merge=True,
            ),
            file_secret_settings,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    """清除缓存并重新加载配置（测试或运行时热更新配置时使用）。"""
    get_settings.cache_clear()
    return get_settings()


def dump_settings(settings: Settings) -> dict[str, Any]:
    """返回脱敏后的配置字典，供启动日志或调试接口使用。"""
    data = settings.model_dump(mode="json")
    data["database"]["postgres"]["password"] = "***"
    data["database"]["url"] = settings.database.safe_url
    data["security"]["jwt"]["secret_key"] = "***"
    data["security"]["crypto"]["secret_key"] = "***"
    return data

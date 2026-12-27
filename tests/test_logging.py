import logging
import os
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from app.core.config import (
    BASE_DIR,
    ConsoleLoggingSettings,
    FileLoggingSettings,
    LoggingSettings,
    Settings,
)
from app.core.logging import ColorFormatter, get_logger, setup_logging

UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """保存并恢复根日志器与 uvicorn 日志器状态，避免测试之间互相污染。"""
    root = logging.getLogger()
    saved_root_handlers = list(root.handlers)
    saved_root_level = root.level
    saved_uvicorn = {
        name: (
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).propagate,
            logging.getLogger(name).level,
        )
        for name in UVICORN_LOGGERS
    }
    yield
    for handler in list(root.handlers):
        if handler not in saved_root_handlers:
            root.removeHandler(handler)
            handler.close()
    root.handlers[:] = saved_root_handlers
    root.setLevel(saved_root_level)
    for name, (handlers, propagate, level) in saved_uvicorn.items():
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers[:] = handlers
        uvicorn_logger.propagate = propagate
        uvicorn_logger.setLevel(level)


@pytest.fixture(autouse=True)
def clean_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("APP_"):
            monkeypatch.delenv(key, raising=False)


def make_logging_settings(
    tmp_path: Path,
    *,
    console: bool = True,
    file: bool = True,
    max_bytes: int = 10 * 1024 * 1024,
    backup_count: int = 5,
) -> tuple[LoggingSettings, Path]:
    log_file = tmp_path / "logs" / "app.log"
    return (
        LoggingSettings(
            level="INFO",
            console=ConsoleLoggingSettings(enabled=console, colored=False),
            file=FileLoggingSettings(
                enabled=file,
                path=str(log_file),
                max_bytes=max_bytes,
                backup_count=backup_count,
            ),
        ),
        log_file,
    )


def flush_handlers() -> None:
    for handler in logging.getLogger().handlers:
        handler.flush()


def test_default_yaml_config_enables_console_and_file_logging() -> None:
    settings = Settings()

    assert settings.logging.level == "DEBUG"  # config.dev.yaml 覆盖
    assert settings.logging.console.enabled is True
    assert settings.logging.console.colored is True
    assert settings.logging.file.enabled is True
    assert settings.logging.file.path == "logs/app.log"
    assert settings.logging.file.file_path == (BASE_DIR / "logs" / "app.log").resolve()
    assert settings.logging.file.max_bytes == 10 * 1024 * 1024
    assert settings.logging.file.backup_count == 5
    assert settings.logging.loggers["asyncio"] == "WARNING"
    assert settings.logging.loggers["aiosqlite"] == "WARNING"
    assert settings.logging.loggers["sqlalchemy.engine"] == "WARNING"


def test_logging_level_accepts_lowercase() -> None:
    settings = LoggingSettings(level="info", loggers={"tests.Noisy": "warning"})  # type: ignore[arg-type]

    assert settings.level == "INFO"
    assert settings.loggers == {"tests.Noisy": "WARNING"}


def test_per_logger_level_overrides_root_level(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    settings.loggers = {"tests.noisy": "WARNING"}
    setup_logging(settings)

    get_logger("tests.noisy").info("noisy info should be filtered")
    get_logger("tests.noisy").warning("noisy warning stays")
    get_logger("tests.app").debug("app debug filtered by root INFO")
    get_logger("tests.app").info("app info stays")
    flush_handlers()

    out = capsys.readouterr().out
    assert "noisy info should be filtered" not in out
    assert "noisy warning stays" in out
    assert "app debug filtered by root INFO" not in out
    assert "app info stays" in out
    assert "noisy warning stays" in log_file.read_text(encoding="utf-8")


def test_setup_logging_writes_console_and_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)

    logger = get_logger("tests.demo")
    logger.info("hello dual logging")
    logger.warning("careful now")
    flush_handlers()

    captured = capsys.readouterr()
    assert "hello dual logging" in captured.out
    assert "| INFO     | tests.demo | hello dual logging" in captured.out
    assert "| WARNING  | tests.demo | careful now" in captured.out
    assert captured.err == ""  # 全部走 stdout，不会混入 stderr

    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert "hello dual logging" in content
    assert "| WARNING  | tests.demo | careful now" in content


def test_setup_logging_is_idempotent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)
    root = logging.getLogger()
    first_handler_count = len(root.handlers)
    first_file_handlers = [h for h in root.handlers if isinstance(h, RotatingFileHandler)]

    setup_logging(settings)
    assert len(root.handlers) == first_handler_count
    second_file_handlers = [h for h in root.handlers if isinstance(h, RotatingFileHandler)]
    assert len(second_file_handlers) == 1
    # 上一次创建的 handler 已被关闭并移除
    assert len(first_file_handlers) == 1
    assert first_file_handlers[0] is not second_file_handlers[0]
    assert first_file_handlers[0].stream is None

    get_logger("tests.demo").info("logged once")
    flush_handlers()

    captured = capsys.readouterr()
    assert captured.out.count("logged once") == 1
    assert log_file.read_text(encoding="utf-8").count("logged once") == 1


def test_file_disabled_does_not_create_log_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path, file=False)
    setup_logging(settings)

    get_logger("tests.demo").info("console only")
    flush_handlers()

    assert "console only" in capsys.readouterr().out
    assert not log_file.exists()


def test_console_disabled_writes_file_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path, console=False)
    setup_logging(settings)

    get_logger("tests.demo").error("file only")
    flush_handlers()

    assert capsys.readouterr().out == ""
    assert "file only" in log_file.read_text(encoding="utf-8")


def test_both_disabled_is_silent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings, log_file = make_logging_settings(tmp_path, console=False, file=False)
    setup_logging(settings)

    get_logger("tests.demo").error("should be silent")
    flush_handlers()

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert not log_file.exists()
    null_handlers = [
        handler for handler in logging.getLogger().handlers if type(handler) is logging.NullHandler
    ]
    assert len(null_handlers) == 1


def test_file_handler_rotates_when_exceeding_max_bytes(tmp_path: Path) -> None:
    settings, log_file = make_logging_settings(tmp_path, max_bytes=300, backup_count=2)
    setup_logging(settings)

    rotating_handlers = [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, RotatingFileHandler) and handler.baseFilename == str(log_file)
    ]
    assert len(rotating_handlers) == 1
    assert rotating_handlers[0].maxBytes == 300
    assert rotating_handlers[0].backupCount == 2

    logger = get_logger("tests.rotation")
    for index in range(20):
        logger.info("rotation message number %02d with some padding to fill the file", index)
    flush_handlers()

    assert log_file.exists()
    assert (tmp_path / "logs" / "app.log.1").exists()
    # backup_count=2，最多保留 2 个备份
    assert not (tmp_path / "logs" / "app.log.3").exists()


def test_max_bytes_zero_uses_plain_file_handler(tmp_path: Path) -> None:
    settings, log_file = make_logging_settings(tmp_path, max_bytes=0)
    setup_logging(settings)

    file_handlers = [
        handler
        for handler in logging.getLogger().handlers
        if type(handler) is logging.FileHandler and handler.baseFilename == str(log_file)
    ]
    assert len(file_handlers) == 1
    assert not isinstance(file_handlers[0], RotatingFileHandler)

    get_logger("tests.demo").info("no rotation")
    flush_handlers()
    assert "no rotation" in log_file.read_text(encoding="utf-8")


def test_uvicorn_loggers_are_captured_by_console_and_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)

    uvicorn_logger = logging.getLogger("uvicorn.access")
    uvicorn_logger.info("GET /api/v1/health 200")
    flush_handlers()

    captured = capsys.readouterr()
    assert "GET /api/v1/health 200" in captured.out
    assert "GET /api/v1/health 200" in log_file.read_text(encoding="utf-8")
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        assert logger.propagate is True
        assert logger.handlers == []


def test_root_level_filters_low_level_messages(tmp_path: Path) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)

    logger = get_logger("tests.demo")
    logger.debug("hidden debug message")
    logger.info("visible info message")
    flush_handlers()

    content = log_file.read_text(encoding="utf-8")
    assert "hidden debug message" not in content
    assert "visible info message" in content


def test_color_formatter_wraps_line_by_level() -> None:
    formatter = ColorFormatter("%(levelname)s|%(message)s")
    record = logging.LogRecord("tests", logging.ERROR, __file__, 1, "boom", (), None)

    output = formatter.format(record)

    assert output.startswith("\x1b[31m")
    assert output.endswith("\x1b[0m")
    assert "ERROR|boom" in output


def test_app_startup_configures_dual_logging_into_project_log_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证 create_app 会按默认配置初始化日志（重定向文件到临时目录）。"""
    from app.core.config import reload_settings
    from app.main import create_app

    log_file = tmp_path / "startup.log"
    monkeypatch.setenv("APP_LOGGING__LEVEL", "INFO")
    monkeypatch.setenv("APP_LOGGING__FILE__ENABLED", "true")
    monkeypatch.setenv("APP_LOGGING__FILE__PATH", str(log_file))
    reload_settings()
    try:
        create_app()
        get_logger("app.startup").info("app created")
        flush_handlers()

        content = log_file.read_text(encoding="utf-8")
        assert "app created" in content
        assert any(
            isinstance(handler, RotatingFileHandler) for handler in logging.getLogger().handlers
        )
    finally:
        monkeypatch.setenv("APP_LOGGING__FILE__ENABLED", "false")
        reload_settings()

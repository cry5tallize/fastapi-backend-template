import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from loguru import logger as loguru_logger

import app.core.logging as logging_module
from app.core.config import (
    BASE_DIR,
    ConsoleLoggingSettings,
    FileLoggingSettings,
    LoggingSettings,
    Settings,
)
from app.core.logging import InterceptHandler, get_logger, setup_logging

UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """测试结束后移除 loguru sink 并恢复标准库 logging 状态，避免互相污染。"""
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
    loguru_logger.remove()
    root.handlers[:] = saved_root_handlers
    root.setLevel(saved_root_level)
    for name, (handlers, propagate, level) in saved_uvicorn.items():
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers[:] = handlers
        uvicorn_logger.propagate = propagate
        uvicorn_logger.setLevel(level)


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


def test_default_yaml_config_enables_console_and_file_logging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 去掉测试基线中的关闭开关，验证 YAML 默认开启文件日志
    monkeypatch.delenv("APP_LOGGING__FILE__ENABLED", raising=False)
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
    assert "{time:YYYY-MM-DD HH:mm:ss}" in settings.logging.format
    assert "{level:<8}" in settings.logging.format
    assert "{name}" in settings.logging.format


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
    sink_ids = setup_logging(settings)
    assert len(sink_ids) == 2

    logger = get_logger("tests.demo")
    logger.info("hello dual logging")
    logger.warning("careful now")

    captured = capsys.readouterr()
    assert "| INFO     | tests.demo | hello dual logging" in captured.out
    assert "| WARNING  | tests.demo | careful now" in captured.out
    assert captured.err == ""  # 全部走 stdout，不会混入 stderr

    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert "| INFO     | tests.demo | hello dual logging" in content
    assert "| WARNING  | tests.demo | careful now" in content
    assert "\x1b[" not in content  # 文件输出不包含颜色控制符


def test_setup_logging_is_idempotent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)
    setup_logging(settings)

    get_logger("tests.demo").info("logged once")

    captured = capsys.readouterr()
    assert captured.out.count("logged once") == 1
    assert log_file.read_text(encoding="utf-8").count("logged once") == 1


def test_file_disabled_does_not_create_log_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path, file=False)
    sink_ids = setup_logging(settings)

    get_logger("tests.demo").info("console only")

    assert len(sink_ids) == 1
    assert "console only" in capsys.readouterr().out
    assert not log_file.exists()


def test_console_disabled_writes_file_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path, console=False)
    sink_ids = setup_logging(settings)

    get_logger("tests.demo").error("file only")

    assert len(sink_ids) == 1
    assert capsys.readouterr().out == ""
    assert "file only" in log_file.read_text(encoding="utf-8")


def test_both_disabled_is_silent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings, log_file = make_logging_settings(tmp_path, console=False, file=False)
    sink_ids = setup_logging(settings)

    get_logger("tests.demo").error("should be silent")

    captured = capsys.readouterr()
    assert sink_ids == []
    assert captured.out == ""
    assert captured.err == ""
    assert not log_file.exists()


def test_file_rotates_when_exceeding_max_bytes_and_keeps_backup_count(tmp_path: Path) -> None:
    settings, log_file = make_logging_settings(tmp_path, max_bytes=300, backup_count=2)
    setup_logging(settings)

    logger = get_logger("tests.rotation")
    for index in range(20):
        logger.info("rotation message number {:02d} with some padding to fill the file", index)

    logs_dir = log_file.parent
    rotated = sorted(p.name for p in logs_dir.iterdir() if p.name != "app.log")
    assert log_file.exists()
    assert len(rotated) == 2  # 最多保留 backup_count 个历史文件
    assert all(name.startswith("app.") and name.endswith(".log") for name in rotated)
    # 当前日志文件不超过轮转阈值，历史文件中包含更早的日志内容
    assert log_file.stat().st_size <= 300
    rotated_content = "".join((logs_dir / name).read_text(encoding="utf-8") for name in rotated)
    current_content = log_file.read_text(encoding="utf-8")
    # 只保留最近的历史文件，最早写入的日志已被 retention 清理
    assert "rotation message number" in rotated_content
    assert "rotation message number 00" not in rotated_content
    assert "rotation message number 00" not in current_content
    assert "\x1b[" not in rotated_content
    assert "rotation message number 19" in current_content
    # 历史文件保留了轮转前的日志，且编号早于当前文件中的最新日志
    rotated_numbers = [int(text.split("number ")[1][:2]) for text in rotated_content.splitlines()]
    assert len(rotated_numbers) >= 3
    assert max(rotated_numbers) <= 18


def test_max_bytes_zero_disables_rotation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path, max_bytes=0, backup_count=0)
    setup_logging(settings)

    logger = get_logger("tests.rotation")
    for index in range(20):
        logger.info("no rotation message {:02d} with padding to exceed 300 bytes easily", index)

    files = [p.name for p in log_file.parent.iterdir()]
    assert files == ["app.log"]
    content = log_file.read_text(encoding="utf-8")
    assert "no rotation message 00" in content
    assert "no rotation message 19" in content


def test_uvicorn_loggers_are_captured_by_console_and_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)

    logging.getLogger("uvicorn.access").info("GET /api/v1/health 200")

    captured = capsys.readouterr()
    assert "uvicorn.access" in captured.out
    assert "GET /api/v1/health 200" in captured.out
    assert "uvicorn.access" in log_file.read_text(encoding="utf-8")
    assert "GET /api/v1/health 200" in log_file.read_text(encoding="utf-8")

    root = logging.getLogger()
    assert any(isinstance(handler, InterceptHandler) for handler in root.handlers)
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        assert logger.propagate is True
        assert logger.handlers == []
        assert logger.level == logging.NOTSET


def test_stdlib_third_party_loggers_respect_per_logger_override(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    settings.loggers = {"tests.stdlib": "WARNING"}
    setup_logging(settings)

    stdlib_logger = logging.getLogger("tests.stdlib")
    stdlib_logger.info("stdlib info should be filtered")
    stdlib_logger.warning("stdlib warning stays")

    out = capsys.readouterr().out
    assert "stdlib info should be filtered" not in out
    assert "| WARNING  | tests.stdlib | stdlib warning stays" in out
    assert "stdlib warning stays" in log_file.read_text(encoding="utf-8")


def test_root_level_filters_low_level_messages(tmp_path: Path) -> None:
    settings, log_file = make_logging_settings(tmp_path)
    setup_logging(settings)

    logger = get_logger("tests.demo")
    logger.debug("hidden debug message")
    logger.info("visible info message")

    content = log_file.read_text(encoding="utf-8")
    assert "hidden debug message" not in content
    assert "visible info message" in content


def test_colorize_follows_colored_setting_and_tty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logging_module, "_supports_color", lambda stream: True)
    colored_settings, _ = make_logging_settings(tmp_path / "colored")
    colored_settings.console.colored = True
    setup_logging(colored_settings)

    get_logger("tests.demo").info("colored message")
    assert "\x1b[" in capsys.readouterr().out

    plain_settings, _ = make_logging_settings(tmp_path / "plain")
    plain_settings.console.colored = False
    setup_logging(plain_settings)

    get_logger("tests.demo").info("plain message")
    out = capsys.readouterr().out
    assert "| INFO     | tests.demo | plain message" in out
    assert "\x1b[" not in out


def test_color_disabled_when_stream_is_not_tty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings, _ = make_logging_settings(tmp_path)
    settings.console.colored = True  # capsys 捕获的 stdout 不是 TTY，应自动关闭颜色
    setup_logging(settings)

    get_logger("tests.demo").info("no ansi in captured output")

    out = capsys.readouterr().out
    assert "no ansi in captured output" in out
    assert "\x1b[" not in out


def test_app_startup_configures_dual_logging_into_log_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证 create_app 会按配置初始化 loguru 双写日志（文件重定向到临时目录）。"""
    from app.core.config import reload_settings
    from app.main import create_app

    log_file = tmp_path / "startup.log"
    monkeypatch.setenv("APP_LOGGING__LEVEL", "INFO")
    monkeypatch.setenv("APP_LOGGING__FILE__ENABLED", "true")
    monkeypatch.setenv("APP_LOGGING__FILE__PATH", str(log_file))
    # 显式关闭导出，避免在项目根目录生成 swagger.yml
    monkeypatch.setenv("APP_OPENAPI__EXPORT__ENABLED", "false")
    reload_settings()
    try:
        create_app()
        get_logger("app.startup").info("app created")

        content = log_file.read_text(encoding="utf-8")
        assert "app created" in content
        assert any(isinstance(h, InterceptHandler) for h in logging.getLogger().handlers)
    finally:
        monkeypatch.setenv("APP_LOGGING__FILE__ENABLED", "false")
        reload_settings()

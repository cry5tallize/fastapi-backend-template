import ctypes
import logging
import os
import sys
import weakref
from logging.handlers import RotatingFileHandler
from typing import TextIO

from app.core.config import LoggingSettings, get_settings

# uvicorn 默认给这些日志器单独配置 handler 且不向 root 传播，
# 收拢后它们的启动/访问日志也会同时写入控制台与文件。
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")

# 记录由 setup_logging 创建的 handler，重复调用时只清理自己创建的，不影响其他库
_managed_handlers: weakref.WeakSet[logging.Handler] = weakref.WeakSet()

_LEVEL_COLORS = {
    logging.DEBUG: "\x1b[36m",  # 青色
    logging.INFO: "\x1b[32m",  # 绿色
    logging.WARNING: "\x1b[33m",  # 黄色
    logging.ERROR: "\x1b[31m",  # 红色
    logging.CRITICAL: "\x1b[1;31m",  # 加粗红色
}
_RESET = "\x1b[0m"


class ColorFormatter(logging.Formatter):
    """按日志级别给整行输出着色，仅用于终端控制台。"""

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        color = _LEVEL_COLORS.get(record.levelno)
        return f"{color}{message}{_RESET}" if color else message


def _enable_windows_ansi() -> None:
    """在 Windows 传统终端中开启 ANSI 转义支持（失败时静默忽略）。"""
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            # ENABLE_VIRTUAL_TERMINAL_PROCESSING
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def _supports_color(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    if sys.platform == "win32":
        _enable_windows_ansi()
    return True


def _build_formatter(settings: LoggingSettings, *, colored: bool) -> logging.Formatter:
    formatter_cls = ColorFormatter if colored else logging.Formatter
    return formatter_cls(settings.format, datefmt=settings.date_format)


def _build_console_handler(settings: LoggingSettings) -> logging.StreamHandler:
    handler: logging.StreamHandler = logging.StreamHandler(sys.stdout)
    colored = settings.console.colored and _supports_color(sys.stdout)
    handler.setFormatter(_build_formatter(settings, colored=colored))
    return handler


def _build_file_handler(settings: LoggingSettings) -> logging.Handler:
    file_settings = settings.file
    path = file_settings.file_path
    path.parent.mkdir(parents=True, exist_ok=True)

    handler: logging.Handler
    if file_settings.max_bytes > 0:
        handler = RotatingFileHandler(
            path,
            maxBytes=file_settings.max_bytes,
            backupCount=file_settings.backup_count,
            encoding=file_settings.encoding,
        )
    else:
        handler = logging.FileHandler(path, encoding=file_settings.encoding)
    handler.setFormatter(_build_formatter(settings, colored=False))
    return handler


def _remove_managed_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        if handler in _managed_handlers:
            logger.removeHandler(handler)
            handler.close()
            _managed_handlers.discard(handler)


def setup_logging(settings: LoggingSettings | None = None) -> None:
    """配置根日志器，支持控制台与文件双写。

    - 控制台：输出到 stdout，可按级别着色（仅 TTY 生效）
    - 文件：输出到配置的日志文件，超过 max_bytes 自动轮转（max_bytes=0 时不轮转）
    - 幂等：重复调用会先移除上次由本函数创建的 handler，避免日志重复输出
    - 同时接管 uvicorn 日志，使其同样双写
    """
    logging_settings = settings or get_settings().logging

    root = logging.getLogger()
    _remove_managed_handlers(root)
    root.setLevel(logging_settings.level)

    handlers: list[logging.Handler] = []
    if logging_settings.console.enabled:
        handlers.append(_build_console_handler(logging_settings))
    if logging_settings.file.enabled:
        handlers.append(_build_file_handler(logging_settings))

    if not handlers:
        # 控制台和文件都关闭时显式静默，避免触发 logging.lastResort 输出到 stderr
        handlers.append(logging.NullHandler())

    for handler in handlers:
        _managed_handlers.add(handler)
        root.addHandler(handler)

    for logger_name in _UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(logger_name)
        for existing in list(uvicorn_logger.handlers):
            uvicorn_logger.removeHandler(existing)
        uvicorn_logger.propagate = True
        # 继承 root 的级别，APP_LOGGING__LEVEL 可统一控制
        uvicorn_logger.setLevel(logging.NOTSET)

    # 针对单个日志器的级别覆盖（如压制 aiosqlite、sqlalchemy.engine 等第三方库的调试输出）
    for logger_name, level in logging_settings.loggers.items():
        logging.getLogger(logger_name).setLevel(level)


def get_logger(name: str | None = None) -> logging.Logger:
    """获取日志器；未传 name 时返回根日志器。"""
    return logging.getLogger(name)

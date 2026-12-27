import ctypes
import inspect
import logging
import os
import sys
from collections.abc import Callable
from typing import Any, TextIO

from loguru import logger as loguru_logger
from loguru._logger import Logger

from app.core.config import LoggingSettings, get_settings

# uvicorn 默认给这些日志器单独配置 handler 且不向 root 传播，
# 收拢后它们的启动/访问日志也会同时写入控制台与文件。
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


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


def _build_level_filter(settings: LoggingSettings) -> Callable[[dict[str, Any]], bool]:
    """按全局级别与 loggers 覆盖规则计算每条日志是否放行。

    前缀匹配且最长前缀优先，例如 "sqlalchemy.engine" 同时匹配
    "sqlalchemy.engine" 与 "sqlalchemy.engine.Engine"。
    """
    default_level = loguru_logger.level(settings.level).no
    overrides = sorted(
        ((prefix, loguru_logger.level(level).no) for prefix, level in settings.loggers.items()),
        key=lambda item: len(item[0]),
        reverse=True,
    )

    def level_filter(record: dict[str, Any]) -> bool:
        name = record["name"] or ""
        threshold = default_level
        for prefix, level_no in overrides:
            if name == prefix or name.startswith(f"{prefix}."):
                threshold = level_no
                break
        return record["level"].no >= threshold

    return level_filter


class InterceptHandler(logging.Handler):
    """把标准库 logging（uvicorn、第三方库等）转发到 loguru，并保留原始日志器名称。"""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = loguru_logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # 跳过 logging 内部与 importlib 的栈帧，让 loguru 记录到真正的调用位置
        frame = inspect.currentframe()
        depth = 0
        while frame is not None:
            filename = frame.f_code.co_filename
            is_logging = filename == logging.__file__
            is_frozen = "importlib" in filename and "_bootstrap" in filename
            if depth > 0 and not (is_logging or is_frozen):
                break
            frame = frame.f_back
            depth += 1

        loguru_logger.opt(depth=depth, exception=record.exc_info).patch(
            lambda log_record: log_record.update(name=record.name)
        ).log(level, "{}", record.getMessage())


def _setup_stdlib_interception() -> None:
    """清空标准库 logging 配置，统一交给 InterceptHandler 转发。"""
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

    for logger_name in _UVICORN_LOGGERS:
        stdlib_logger = logging.getLogger(logger_name)
        for handler in list(stdlib_logger.handlers):
            stdlib_logger.removeHandler(handler)
        stdlib_logger.propagate = True
        # 由 loguru 的 filter 统一决定级别
        stdlib_logger.setLevel(logging.NOTSET)


def setup_logging(settings: LoggingSettings | None = None) -> list[int]:
    """基于 loguru 配置日志，支持控制台与文件双写，返回创建的 sink id 列表。

    - 控制台：输出到 stdout，可按级别着色（仅 TTY 生效）
    - 文件：输出到配置的日志文件，超过 max_bytes 自动轮转，保留 backup_count 个历史文件
    - 幂等：每次调用先移除全部 loguru sink 再重新添加，不会重复输出
    - 同时接管 uvicorn 与标准库 logging，使其同样双写
    """
    logging_settings = settings or get_settings().logging

    # 清除旧 sink（包括 loguru 默认的 stderr sink），避免重复输出与文件句柄泄漏
    loguru_logger.remove()

    level_filter = _build_level_filter(logging_settings)
    sink_ids: list[int] = []

    if logging_settings.console.enabled:
        colored = logging_settings.console.colored and _supports_color(sys.stdout)
        sink_ids.append(
            loguru_logger.add(
                sys.stdout,
                level=0,
                filter=level_filter,
                format=logging_settings.format,
                colorize=colored,
            )
        )

    if logging_settings.file.enabled:
        file_settings = logging_settings.file
        file_path = file_settings.file_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        rotating = file_settings.max_bytes > 0
        sink_ids.append(
            loguru_logger.add(
                file_path,
                level=0,
                filter=level_filter,
                format=logging_settings.format,
                colorize=False,
                encoding=file_settings.encoding,
                rotation=file_settings.max_bytes if rotating else None,
                retention=file_settings.backup_count if rotating else None,
            )
        )

    _setup_stdlib_interception()
    return sink_ids


def get_logger(name: str | None = None) -> Logger:
    """获取 loguru 日志器；传入 name 时以该名称替换日志中的 {name} 字段。"""
    if name is None:
        return loguru_logger
    return loguru_logger.patch(lambda record: record.update(name=name))

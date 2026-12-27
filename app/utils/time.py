"""时间工具：项目统一使用 UTC 毫秒时间戳（13 位整数）存储与传输。

格式化/解析默认使用本地时区；需要固定时区时传入 IANA 时区名（如 "Asia/Shanghai"）
或 tzinfo 对象（如 timezone.utc）。
"""

from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

from app.core.clock import now_ms

DEFAULT_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

__all__ = [
    "DEFAULT_DATETIME_FORMAT",
    "datetime_to_ms",
    "end_of_day_ms",
    "format_datetime",
    "format_iso",
    "format_ms",
    "ms_to_datetime",
    "now_ms",
    "parse_ms",
    "start_of_day_ms",
]


def _resolve_tz(tz: str | tzinfo | None) -> tzinfo | None:
    if tz is None or isinstance(tz, tzinfo):
        return tz
    return ZoneInfo(tz)


def ms_to_datetime(ms: int, tz: str | tzinfo | None = None) -> datetime:
    """毫秒时间戳转带时区的 datetime；tz 为空时使用本地时区。"""
    tzinfo_ = _resolve_tz(tz)
    if tzinfo_ is None:
        return datetime.fromtimestamp(ms / 1000).astimezone()
    return datetime.fromtimestamp(ms / 1000, tz=tzinfo_)


def datetime_to_ms(dt: datetime) -> int:
    """datetime 转毫秒时间戳（整数，向下取整到毫秒）；naive datetime 按本地时区解释。"""
    if dt.tzinfo is None:
        dt = dt.astimezone()
    delta = dt.astimezone(UTC) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1000 + delta.microseconds // 1000


def format_datetime(
    dt: datetime,
    fmt: str = DEFAULT_DATETIME_FORMAT,
    tz: str | tzinfo | None = None,
) -> str:
    """格式化 datetime；传入 tz 时先转换到目标时区，naive datetime 按本地时区解释。"""
    tzinfo_ = _resolve_tz(tz)
    if dt.tzinfo is None:
        dt = dt.astimezone()
    if tzinfo_ is not None:
        dt = dt.astimezone(tzinfo_)
    return dt.strftime(fmt)


def format_ms(
    ms: int,
    fmt: str = DEFAULT_DATETIME_FORMAT,
    tz: str | tzinfo | None = None,
) -> str:
    """毫秒时间戳格式化为字符串，默认格式 "YYYY-MM-DD HH:MM:SS"，默认本地时区。"""
    return ms_to_datetime(ms, tz).strftime(fmt)


def format_iso(ms: int, tz: str | tzinfo | None = None) -> str:
    """毫秒时间戳格式化为带时区偏移的 ISO 8601 字符串（精确到毫秒）。"""
    return ms_to_datetime(ms, tz).isoformat(timespec="milliseconds")


def parse_ms(
    value: str,
    fmt: str = DEFAULT_DATETIME_FORMAT,
    tz: str | tzinfo | None = None,
) -> int:
    """把时间字符串按 fmt 解析为毫秒时间戳；字符串不带时区时按 tz（默认本地时区）解释。"""
    dt = datetime.strptime(value, fmt)
    if dt.tzinfo is None:
        tzinfo_ = _resolve_tz(tz)
        if tzinfo_ is None:
            dt = dt.astimezone()
        else:
            dt = dt.replace(tzinfo=tzinfo_)
    return datetime_to_ms(dt)


def start_of_day_ms(ms: int | None = None, tz: str | tzinfo | None = None) -> int:
    """返回所在自然日 00:00:00.000 的毫秒时间戳；ms 为空时取当前时间。"""
    current = ms_to_datetime(now_ms() if ms is None else ms, tz)
    start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    return datetime_to_ms(start)


def end_of_day_ms(ms: int | None = None, tz: str | tzinfo | None = None) -> int:
    """返回所在自然日 23:59:59.999 的毫秒时间戳；ms 为空时取当前时间。"""
    current = ms_to_datetime(now_ms() if ms is None else ms, tz)
    start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    next_day = (start + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return datetime_to_ms(next_day) - 1

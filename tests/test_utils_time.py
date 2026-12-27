from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.utils.time import (
    datetime_to_ms,
    end_of_day_ms,
    format_datetime,
    format_iso,
    format_ms,
    ms_to_datetime,
    now_ms,
    parse_ms,
    start_of_day_ms,
)

MS = 1_700_000_000_123  # 2023-11-14 22:13:20.123 UTC
SHANGHAI = timezone(timedelta(hours=8))


def test_ms_to_datetime_and_back() -> None:
    dt_utc = ms_to_datetime(MS, "UTC")
    assert dt_utc == datetime(2023, 11, 14, 22, 13, 20, 123000, tzinfo=UTC)
    assert ms_to_datetime(MS, SHANGHAI).isoformat() == "2023-11-15T06:13:20.123000+08:00"
    assert datetime_to_ms(dt_utc) == MS
    assert datetime_to_ms(ms_to_datetime(MS, SHANGHAI)) == MS
    assert isinstance(datetime_to_ms(dt_utc), int)


def test_ms_to_datetime_defaults_to_local_timezone() -> None:
    dt = ms_to_datetime(MS)
    assert dt.tzinfo is not None
    assert datetime_to_ms(dt) == MS


def test_datetime_to_ms_naive_uses_local_timezone() -> None:
    naive = datetime(2023, 11, 14, 22, 13, 20, 123000)
    assert datetime_to_ms(naive) == datetime_to_ms(naive.astimezone())


def test_datetime_to_ms_truncates_to_millisecond() -> None:
    dt = datetime(2023, 11, 14, 22, 13, 20, 123999, tzinfo=UTC)
    assert datetime_to_ms(dt) == MS


def test_now_ms_is_13_digit_timestamp() -> None:
    value = now_ms()
    assert len(str(value)) == 13
    assert abs(value - datetime_to_ms(datetime.now(UTC))) < 1000


def test_format_ms_default_and_custom_format() -> None:
    assert format_ms(MS, tz="UTC") == "2023-11-14 22:13:20"
    assert format_ms(MS, tz=SHANGHAI) == "2023-11-15 06:13:20"
    assert format_ms(MS, "%Y/%m/%d %H:%M", tz="Asia/Shanghai") == "2023/11/15 06:13"
    assert format_ms(MS, "%Y-%m-%d %H:%M:%S", tz=UTC) == "2023-11-14 22:13:20"


def test_format_ms_with_iana_zone_name() -> None:
    assert format_ms(MS, tz="Asia/Shanghai") == format_ms(MS, tz=SHANGHAI)


def test_format_iso_includes_milliseconds_and_offset() -> None:
    assert format_iso(MS, tz="UTC") == "2023-11-14T22:13:20.123+00:00"
    assert format_iso(MS, tz=SHANGHAI) == "2023-11-15T06:13:20.123+08:00"


def test_parse_ms_roundtrip() -> None:
    assert parse_ms("2023-11-14 22:13:20", tz=UTC) == 1_700_000_000_000
    text = format_ms(MS, "%Y-%m-%d %H:%M:%S", tz=SHANGHAI)
    assert parse_ms(text, tz=SHANGHAI) == 1_700_000_000_000
    # 自定义格式（秒字段缺省为 0）
    assert parse_ms("2023/11/15 06:13", "%Y/%m/%d %H:%M", tz=SHANGHAI) == 1_699_999_980_000


def test_parse_ms_naive_uses_tz_or_local(monkeypatch: pytest.MonkeyPatch) -> None:
    # 不传 tz 时按本地时区解释：与 format_ms 本地格式互逆
    text = format_ms(MS, fmt="%Y-%m-%d %H:%M:%S.%f")
    assert parse_ms(text, fmt="%Y-%m-%d %H:%M:%S.%f") == MS


def test_format_datetime_converts_timezone() -> None:
    dt = datetime(2023, 11, 14, 22, 13, 20, tzinfo=UTC)
    assert format_datetime(dt, tz=SHANGHAI) == "2023-11-15 06:13:20"
    assert format_datetime(dt) == "2023-11-14 22:13:20"


def test_start_and_end_of_day_ms() -> None:
    start = start_of_day_ms(MS, tz=SHANGHAI)
    end = end_of_day_ms(MS, tz=SHANGHAI)
    assert format_ms(start, tz=SHANGHAI) == "2023-11-15 00:00:00"
    assert format_ms(end, tz=SHANGHAI) == "2023-11-15 23:59:59"
    assert end - start == 86_399_999
    assert start <= MS <= end

    utc_start = start_of_day_ms(MS, tz="UTC")
    utc_end = end_of_day_ms(MS, tz="UTC")
    assert format_ms(utc_start, tz="UTC") == "2023-11-14 00:00:00"
    assert format_ms(utc_end, tz="UTC") == "2023-11-14 23:59:59"


def test_start_and_end_of_day_default_to_now() -> None:
    start = start_of_day_ms()
    end = end_of_day_ms()
    current = now_ms()
    assert start <= current <= end
    assert end - start == 86_399_999


def test_parse_ms_invalid_raises_value_error() -> None:
    with pytest.raises(ValueError):
        parse_ms("not-a-date", tz="UTC")

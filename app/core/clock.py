import time


def now_ms() -> int:
    """当前 UTC 毫秒时间戳（13 位整数），项目中所有时间字段统一使用该格式。"""
    return time.time_ns() // 1_000_000

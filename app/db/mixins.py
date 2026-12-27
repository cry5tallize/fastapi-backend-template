from sqlalchemy import BigInteger
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import now_ms

# deleted_at 的默认值：-1 表示未删除，已删除时存放毫秒时间戳
NOT_DELETED = -1


class TimestampMixin:
    """为模型添加毫秒时间戳字段。

    - created_at：创建时间，写入时由 Python 侧生成当前 UTC 毫秒时间戳
    - updated_at：更新时间，写入与每次 UPDATE 时自动刷新

    使用 BIGINT 存储（SQLite 与 PostgreSQL 通用），避免数据库时间函数在
    不同驱动/时区下的差异；如需排序或范围查询可直接按整数比较与建索引。
    """

    created_at: Mapped[int] = mapped_column(BigInteger, default=now_ms, nullable=False)
    updated_at: Mapped[int] = mapped_column(
        BigInteger,
        default=now_ms,
        onupdate=now_ms,
        nullable=False,
    )


from sqlalchemy import BigInteger, ColumnElement, text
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


class SoftDeleteMixin:
    """为模型添加软删除字段与方法。

    - deleted_at：BIGINT，默认 -1 表示未删除；删除后为该次删除的 UTC 毫秒时间戳
    - is_deleted：属性，判断是否已删除
    - soft_delete()：标记删除（写入当前毫秒时间戳），重复调用不会覆盖首次删除时间
    - restore()：恢复为未删除（deleted_at 重置为 -1）
    - not_deleted()：查询条件，等价于 ``Model.deleted_at == -1``

    注意：所有查询都需要自行加上 ``Model.not_deleted()`` 过滤条件，
    否则会查出已软删除的记录。
    """

    deleted_at: Mapped[int] = mapped_column(
        BigInteger,
        default=NOT_DELETED,
        server_default=text(str(NOT_DELETED)),
        nullable=False,
        index=True,
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at != NOT_DELETED

    def soft_delete(self) -> None:
        if not self.is_deleted:
            self.deleted_at = now_ms()

    def restore(self) -> None:
        self.deleted_at = NOT_DELETED

    @classmethod
    def not_deleted(cls) -> ColumnElement[bool]:
        return cls.deleted_at == NOT_DELETED  # type: ignore[attr-defined]

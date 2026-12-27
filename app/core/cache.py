"""通用本地缓存组件：封装 cachebox.VTTLCache，支持按条目 TTL 与 JSON 文件持久化。

特性：
- 底层使用 cachebox.VTTLCache：线程安全、O(1) 读写、支持单条目 TTL 与 maxsize 淘汰
- 持久化：每次写操作后把未过期条目原子写入 JSON 文件（临时文件 + os.replace），
  进程重启后自动恢复未过期条目及其剩余 TTL
- 值必须是 JSON 可序列化类型（dict / list / str / int / float / bool / None）
- 每个进程各自持有一份内存缓存，适用于单进程或本地开发；多实例部署请换用 Redis 等集中式缓存

用法::

    from app.core.cache import get_cache

    cache = get_cache()
    cache.set("user:1", {"name": "alice"}, ttl=60)   # 60 秒后过期
    cache.get("user:1")                              # {'name': 'alice'}
    cache.exists("user:1")                           # True
    cache.delete("user:1")
"""

import json
import os
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from cachebox import VTTLCache

from app.core.config import CacheSettings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# 区分「未传 ttl」与「显式传 ttl=None」的哨兵
_UNSET: Any = object()
# cachebox 的 get / pop 默认值哨兵，用于区分「键不存在」与「值为 None」
_MISSING: Any = object()
_CACHE_FILE_VERSION = 1


def _normalize_ttl(ttl: Any) -> float | None:
    if ttl is None:
        return None
    if isinstance(ttl, timedelta):
        ttl = ttl.total_seconds()
    value = float(ttl)
    if value != value:  # NaN
        raise ValueError("ttl must be a number, timedelta or None")
    return value


class LocalCache:
    """基于 cachebox.VTTLCache 的本地缓存，可选 JSON 文件持久化。

    :param settings: 缓存配置；不传时读取 ``get_settings().cache``
    """

    def __init__(self, settings: CacheSettings | None = None) -> None:
        config = settings or get_settings().cache
        self._default_ttl: float | None = config.default_ttl
        self._auto_persist = config.auto_persist
        self._path: Path | None = config.file_path if config.persist else None
        self._lock = threading.RLock()
        self._cache: VTTLCache = VTTLCache(maxsize=config.maxsize)
        self._load()

    # ------------------------------------------------------------------ 内部工具

    @staticmethod
    def _validate_key(key: str) -> None:
        if not isinstance(key, str):
            raise TypeError("Cache key must be a str")
        if not key:
            raise ValueError("Cache key must not be empty")

    def _resolve_ttl(self, ttl: Any) -> float | None:
        """ttl 未传时使用 default_ttl；显式 None 表示永不过期；支持秒数或 timedelta。"""
        if ttl is _UNSET:
            ttl = self._default_ttl
        return _normalize_ttl(ttl)

    def _persist_if_needed(self) -> None:
        if self._path is not None and self._auto_persist:
            self._save()

    def _load(self) -> None:
        if self._path is None or not self._path.is_file():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            entries = data.get("entries", {}) if isinstance(data, dict) else None
            if not isinstance(entries, dict):
                raise ValueError("Invalid cache file structure")

            now = time.time()
            loaded = 0
            for key, entry in entries.items():
                if not isinstance(key, str) or not isinstance(entry, dict) or "value" not in entry:
                    continue
                expires_at = entry.get("expires_at")
                if expires_at is not None:
                    remaining = float(expires_at) - now
                    if remaining <= 0:
                        continue
                    self._cache.insert(key, entry["value"], ttl=remaining)
                else:
                    self._cache.insert(key, entry["value"])
                loaded += 1
            logger.debug("Loaded {} cache entries from {}", loaded, self._path)
        except Exception:
            logger.warning(
                "Failed to load local cache file {}, starting with an empty cache",
                self._path,
                exc_info=True,
            )
            self._cache.clear()

    def _save(self) -> None:
        if self._path is None:
            return

        now = time.time()
        entries: dict[str, dict[str, Any]] = {}
        for key, value, remaining in self._cache.items_with_expire():
            if remaining is not None and remaining <= 0:
                continue
            entries[key] = {
                "value": value,
                "expires_at": now + remaining if remaining is not None else None,
            }

        payload = {"version": _CACHE_FILE_VERSION, "entries": entries}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=f"{self._path.name}.", suffix=".tmp", dir=self._path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                json.dump(payload, fp, ensure_ascii=False)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp_path, self._path)
        except BaseException:
            Path(tmp_path).unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------------ 基础读写

    def get(self, key: str, default: Any = None) -> Any:
        self._validate_key(key)
        with self._lock:
            value = self._cache.get(key, _MISSING)
        return default if value is _MISSING else value

    def set(self, key: str, value: Any, ttl: float | timedelta | None = _UNSET) -> None:
        """写入缓存。

        - ttl 不传：使用配置的 default_ttl（默认不过期）
        - ttl=None：显式设置永不过期
        - ttl 为正数或 timedelta：到期后自动失效
        - ttl <= 0：立即失效，等价于删除该键
        - 持久化开启时 value 必须是 JSON 可序列化类型
        """
        self._validate_key(key)
        seconds = self._resolve_ttl(ttl)
        with self._lock:
            if seconds is not None and seconds <= 0:
                self.delete(key)
                return
            if self._path is not None:
                try:
                    json.dumps(value)
                except (TypeError, ValueError) as exc:
                    raise TypeError(
                        f"Cache value for key {key!r} is not JSON serializable"
                    ) from exc
            self._cache.insert(key, value, ttl=seconds)
            self._persist_if_needed()

    def delete(self, key: str) -> bool:
        """删除指定键，键存在并删除成功返回 True。"""
        self._validate_key(key)
        with self._lock:
            removed = self._cache.pop(key, _MISSING)
            if removed is _MISSING:
                return False
            self._persist_if_needed()
            return True

    def exists(self, key: str) -> bool:
        self._validate_key(key)
        with self._lock:
            return bool(self._cache.contains(key))

    def get_or_set(
        self,
        key: str,
        factory: Callable[[], Any],
        ttl: float | timedelta | None = _UNSET,
    ) -> Any:
        """键存在则返回缓存值，否则调用 factory 生成并写入（factory 在锁内执行）。"""
        self._validate_key(key)
        with self._lock:
            value = self.get(key, _MISSING)
            if value is not _MISSING:
                return value
            new_value = factory()
            self.set(key, new_value, ttl=ttl)
            return new_value

    def ttl(self, key: str) -> float | None:
        """返回键的剩余有效秒数；键不存在抛 KeyError，永不过期返回 None。"""
        self._validate_key(key)
        with self._lock:
            value, remaining = self._cache.get_with_expire(key, _MISSING)
        if value is _MISSING:
            raise KeyError(key)
        return remaining

    # ------------------------------------------------------------------ 批量 / 维护

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._cache.keys())

    def items(self) -> list[tuple[str, Any]]:
        with self._lock:
            return [(key, value) for key, value in self._cache.items()]

    def values(self) -> list[Any]:
        with self._lock:
            return list(self._cache.values())

    def clear(self) -> None:
        """清空全部缓存条目（持久化开启时同步清空 JSON 文件）。"""
        with self._lock:
            self._cache.clear()
            self._persist_if_needed()

    def flush(self) -> None:
        """把当前缓存立即写入 JSON 文件（auto_persist=false 时使用）。"""
        with self._lock:
            self._save()

    def close(self) -> None:
        """关闭缓存：写入尚未落盘的数据。"""
        self.flush()

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and self.exists(key)

    def __len__(self) -> int:
        with self._lock:
            return len(self._cache)


_default_cache: LocalCache | None = None
_default_cache_lock = threading.Lock()


def get_cache() -> LocalCache:
    """获取应用级本地缓存单例（使用 ``get_settings().cache`` 配置）。"""
    global _default_cache
    if _default_cache is None:
        with _default_cache_lock:
            if _default_cache is None:
                _default_cache = LocalCache()
    return _default_cache


def reset_cache() -> None:
    """关闭并清除应用级缓存单例（测试或重新加载配置后使用）。"""
    global _default_cache
    with _default_cache_lock:
        if _default_cache is not None:
            _default_cache.close()
            _default_cache = None

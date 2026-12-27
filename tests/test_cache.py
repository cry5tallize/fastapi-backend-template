import json
import time
from datetime import timedelta
from pathlib import Path

import pytest

from app.core.cache import LocalCache, get_cache, reset_cache
from app.core.config import BASE_DIR, CacheSettings, Settings


def make_cache(tmp_path: Path | None = None, **overrides) -> LocalCache:
    if tmp_path is not None:
        overrides.setdefault("persist", True)
        overrides.setdefault("path", str(tmp_path / "cache.json"))
    else:
        overrides.setdefault("persist", False)
    return LocalCache(CacheSettings(**overrides))


def test_set_get_exists_delete_clear() -> None:
    cache = make_cache()

    cache.set("user:1", {"name": "alice"})
    assert cache.get("user:1") == {"name": "alice"}
    assert cache.exists("user:1") is True
    assert "user:1" in cache
    assert len(cache) == 1
    assert cache.keys() == ["user:1"]
    assert cache.items() == [("user:1", {"name": "alice"})]
    assert cache.values() == [{"name": "alice"}]
    # 覆盖写入
    cache.set("user:1", {"name": "bob"})
    assert cache.get("user:1") == {"name": "bob"}

    assert cache.delete("user:1") is True
    assert cache.delete("user:1") is False
    assert cache.get("user:1") is None
    assert cache.get("user:1", "fallback") == "fallback"

    cache.set("a", 1)
    cache.set("b", 2)
    cache.clear()
    assert len(cache) == 0
    assert cache.keys() == []


def test_none_value_is_distinguishable_from_missing_key() -> None:
    cache = make_cache()

    cache.set("nullable", None)

    assert cache.exists("nullable") is True
    assert cache.get("nullable", "fallback") is None
    assert cache.delete("nullable") is True


def test_key_validation() -> None:
    cache = make_cache()

    with pytest.raises(TypeError):
        cache.set(123, "value")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cache.get("")
    with pytest.raises(KeyError):
        cache.ttl("missing")


def test_ttl_entry_expires() -> None:
    cache = make_cache()

    cache.set("short", "value", ttl=0.08)
    assert cache.get("short") == "value"
    remaining = cache.ttl("short")
    assert remaining is not None and 0 < remaining <= 0.08

    time.sleep(0.12)
    assert cache.get("short", "expired") == "expired"
    assert cache.exists("short") is False
    with pytest.raises(KeyError):
        cache.ttl("short")


def test_ttl_accepts_timedelta() -> None:
    cache = make_cache()

    cache.set("long", "value", ttl=timedelta(seconds=30))

    remaining = cache.ttl("long")
    assert remaining is not None and 29 < remaining <= 30
    assert cache.get("long") == "value"


def test_non_positive_ttl_deletes_entry() -> None:
    cache = make_cache()
    cache.set("k", "v")

    cache.set("k", "v2", ttl=0)
    assert cache.exists("k") is False

    cache.set("k", "v")
    cache.set("k", "v2", ttl=-5)
    assert cache.exists("k") is False


def test_default_ttl_and_explicit_none_never_expire() -> None:
    cache = make_cache(default_ttl=0.08)

    cache.set("uses_default", 1)
    cache.set("never_expires", 2, ttl=None)
    cache.set("explicit", 3, ttl=10)

    assert 0 < cache.ttl("uses_default") <= 0.08
    assert cache.ttl("never_expires") is None
    assert cache.ttl("explicit") is not None

    time.sleep(0.12)
    assert cache.exists("uses_default") is False
    assert cache.get("never_expires") == 2
    assert cache.get("explicit") == 3


def test_get_or_set_calls_factory_once() -> None:
    cache = make_cache()
    calls: list[int] = []

    def factory() -> dict[str, int]:
        calls.append(1)
        return {"computed": len(calls)}

    first = cache.get_or_set("key", factory, ttl=10)
    second = cache.get_or_set("key", factory, ttl=10)

    assert first == second == {"computed": 1}
    assert len(calls) == 1


def test_maxsize_evicts_oldest_entry() -> None:
    cache = make_cache(maxsize=2)

    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)

    assert cache.keys() == ["b", "c"]
    assert cache.get("a") is None


def test_json_persistence_roundtrip(tmp_path: Path) -> None:
    cache_file = tmp_path / "nested" / "cache.json"
    cache = make_cache(tmp_path, path=str(cache_file))

    cache.set("str", "hello")
    cache.set("int", 42)
    cache.set("dict", {"user": "alice", "roles": ["admin"]})
    cache.set("none", None)
    cache.set("with_ttl", "soon", ttl=60)
    cache.close()

    raw = json.loads(cache_file.read_text(encoding="utf-8"))
    assert raw["version"] == 1
    assert raw["entries"]["str"] == {"value": "hello", "expires_at": None}
    assert raw["entries"]["dict"]["value"] == {"user": "alice", "roles": ["admin"]}
    assert raw["entries"]["with_ttl"]["value"] == "soon"
    assert raw["entries"]["with_ttl"]["expires_at"] > time.time()
    # 原子写入不会残留临时文件
    assert [p.name for p in cache_file.parent.iterdir()] == ["cache.json"]

    reloaded = make_cache(tmp_path, path=str(cache_file))
    assert reloaded.get("str") == "hello"
    assert reloaded.get("int") == 42
    assert reloaded.get("dict") == {"user": "alice", "roles": ["admin"]}
    assert reloaded.exists("none") is True
    assert reloaded.get("with_ttl") == "soon"
    remaining = reloaded.ttl("with_ttl")
    assert remaining is not None and 0 < remaining <= 60


def test_persisted_entries_keep_remaining_ttl_after_restart(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache = make_cache(tmp_path, path=str(cache_file))
    cache.set("short", "value", ttl=0.2)

    time.sleep(0.08)
    restarted = make_cache(tmp_path, path=str(cache_file))

    remaining = restarted.ttl("short")
    assert remaining is not None
    assert 0 < remaining < 0.15  # 剩余 TTL 被保留，而不是重置为 0.2

    time.sleep(0.16)
    assert restarted.exists("short") is False


def test_expired_entries_are_skipped_when_loading(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(
        json.dumps(
            {
                "version": 1,
                "entries": {
                    "expired": {"value": "old", "expires_at": time.time() - 10},
                    "alive": {"value": "new", "expires_at": time.time() + 60},
                    "forever": {"value": "always", "expires_at": None},
                },
            }
        ),
        encoding="utf-8",
    )

    cache = make_cache(tmp_path, path=str(cache_file))

    assert cache.exists("expired") is False
    assert cache.get("alive") == "new"
    assert cache.get("forever") == "always"


def test_mutations_are_persisted(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache = make_cache(tmp_path, path=str(cache_file))
    cache.set("a", 1)
    cache.set("b", 2)

    assert cache.delete("a") is True
    assert make_cache(tmp_path, path=str(cache_file)).keys() == ["b"]

    cache.set("c", 3)
    cache.clear()
    assert make_cache(tmp_path, path=str(cache_file)).keys() == []
    assert json.loads(cache_file.read_text(encoding="utf-8"))["entries"] == {}


def test_auto_persist_false_requires_flush_or_close(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache = make_cache(tmp_path, path=str(cache_file), auto_persist=False)

    cache.set("k", "v")
    assert not cache_file.exists()

    cache.flush()
    assert cache_file.exists()
    assert make_cache(tmp_path, path=str(cache_file)).get("k") == "v"

    cache.set("k2", "v2")
    cache.set("k", "v3")
    cache.close()
    reloaded = make_cache(tmp_path, path=str(cache_file))
    assert reloaded.get("k") == "v3"
    assert reloaded.get("k2") == "v2"


def test_corrupted_cache_file_falls_back_to_empty(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache_file.write_text("{not valid json", encoding="utf-8")

    cache = make_cache(tmp_path, path=str(cache_file))

    assert cache.keys() == []
    cache.set("fresh", 1)
    assert make_cache(tmp_path, path=str(cache_file)).get("fresh") == 1


def test_invalid_structure_falls_back_to_empty(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(json.dumps({"version": 1, "entries": [1, 2, 3]}), encoding="utf-8")

    cache = make_cache(tmp_path, path=str(cache_file))

    assert cache.keys() == []


def test_non_serializable_value_is_rejected(tmp_path: Path) -> None:
    cache = make_cache(tmp_path, path=str(tmp_path / "cache.json"))

    with pytest.raises(TypeError):
        cache.set("object", object())

    # 校验在写入前完成，内存中也不会留下脏数据
    assert cache.exists("object") is False


def test_persist_disabled_does_not_create_file(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache = make_cache(tmp_path, persist=False, path=str(cache_file))

    cache.set("k", "v")

    assert not cache_file.exists()
    assert cache.get("k") == "v"


def test_yaml_default_cache_settings() -> None:
    settings = Settings()

    assert settings.cache.persist is False  # conftest 中设置了 APP_CACHE__PERSIST=false


def test_cache_defaults_from_yaml_without_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_CACHE__PERSIST", raising=False)
    monkeypatch.delenv("APP_CACHE__PATH", raising=False)

    settings = Settings()

    assert settings.cache.persist is True
    assert settings.cache.path == "data/cache.json"
    assert settings.cache.file_path == (BASE_DIR / "data" / "cache.json").resolve()
    assert settings.cache.maxsize == 10_000
    assert settings.cache.default_ttl is None
    assert settings.cache.auto_persist is True


def test_get_cache_singleton_and_reset() -> None:
    reset_cache()
    first = get_cache()
    assert get_cache() is first

    first.set("singleton", 1)
    reset_cache()

    second = get_cache()
    assert second is not first
    assert second.get("singleton") is None

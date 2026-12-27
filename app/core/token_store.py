"""JWT 吊销名单（jti 黑名单）：基于本地缓存 + JSON 持久化，实现有状态的「注销后立即失效」。

- 每个 JWT 都带有唯一 ID（jti），吊销时把 jti 写入缓存，TTL 设为令牌剩余有效期
- 令牌自然过期后黑名单条目自动清理，不会无限增长
- 本地缓存开启持久化时，应用重启后吊销记录仍然有效（见 data/cache.json）
- 仅支持单进程本地缓存；多实例部署请替换为 Redis 等集中式缓存的同 key 实现
"""

from app.core.cache import get_cache
from app.core.clock import now_ms
from app.core.logging import get_logger

logger = get_logger(__name__)

REVOKED_PREFIX = "jwt:revoked:"


def _revoked_key(jti: str) -> str:
    return f"{REVOKED_PREFIX}{jti}"


def revoke_jti(jti: str, ttl_seconds: float) -> bool:
    """把 jti 加入吊销名单，ttl_seconds 为剩余有效秒数（<=0 时不写入，返回 False）。"""
    if not jti:
        raise ValueError("jti must not be empty")
    if ttl_seconds <= 0:
        return False
    get_cache().set(_revoked_key(jti), now_ms(), ttl=ttl_seconds)
    logger.info("JWT revoked: jti={} ttl={:.0f}s", jti, ttl_seconds)
    return True


def is_jti_revoked(jti: str) -> bool:
    """判断 jti 是否已被吊销。"""
    return get_cache().exists(_revoked_key(jti))


def revoked_jti_list() -> list[str]:
    """返回当前所有已吊销且尚未过期的 jti（用于排查/测试）。"""
    prefix = REVOKED_PREFIX
    return [key[len(prefix) :] for key in get_cache().keys() if key.startswith(prefix)]


def clear_revoked_tokens() -> int:
    """清空吊销名单，返回清除的条目数。"""
    cache = get_cache()
    keys = [key for key in cache.keys() if key.startswith(REVOKED_PREFIX)]
    for key in keys:
        cache.delete(key)
    return len(keys)

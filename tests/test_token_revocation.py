import time
from datetime import timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient

import app.core.token_store as token_store
from app.core.cache import LocalCache, get_cache
from app.core.config import CacheSettings
from app.core.exceptions import (
    AppError,
    TokenExpiredError,
    TokenInvalidError,
    TokenRevokedError,
    UnauthorizedError,
)
from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    revoke_token,
)

SESSION_URL = "/api/v1/auth/session"
LOGOUT_URL = "/api/v1/auth/logout"


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------- JWT 唯一 ID 与吊销名单 ----------------


def test_access_token_carries_unique_jti() -> None:
    first = create_access_token("1")
    second = create_access_token("1")

    first_payload = decode_token(first, expected_type=TOKEN_TYPE_ACCESS)
    second_payload = decode_token(second, expected_type=TOKEN_TYPE_ACCESS)

    assert first_payload["sub"] == "1"
    assert len(first_payload["jti"]) == 32
    assert first_payload["jti"] != second_payload["jti"]


def test_revoke_token_blocks_decode() -> None:
    token = create_access_token("1", {"role": "admin"})
    payload = decode_token(token, expected_type=TOKEN_TYPE_ACCESS)

    assert revoke_token(token, expected_type=TOKEN_TYPE_ACCESS) is True

    assert token_store.is_jti_revoked(payload["jti"]) is True
    assert payload["jti"] in token_store.revoked_jti_list()
    with pytest.raises(TokenRevokedError) as exc_info:
        decode_token(token, expected_type=TOKEN_TYPE_ACCESS)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "token_revoked"
    assert isinstance(exc_info.value, UnauthorizedError)
    assert isinstance(exc_info.value, AppError)

    # 内部流程可显式跳过吊销检查
    assert decode_token(token, check_revoked=False)["sub"] == "1"


def test_revoking_one_token_does_not_affect_another() -> None:
    first = create_access_token("1")
    second = create_access_token("1")

    revoke_token(first)

    with pytest.raises(TokenRevokedError):
        decode_token(first)
    assert decode_token(second)["sub"] == "1"


def test_revoke_refresh_token() -> None:
    refresh = create_refresh_token("1")

    assert revoke_token(refresh, expected_type=TOKEN_TYPE_REFRESH) is True

    with pytest.raises(TokenRevokedError):
        decode_token(refresh, expected_type=TOKEN_TYPE_REFRESH)
    # 类型不符的令牌在吊销前就会被拒绝
    access = create_access_token("1")
    with pytest.raises(TokenInvalidError):
        revoke_token(access, expected_type=TOKEN_TYPE_REFRESH)


def test_revoke_token_is_idempotent() -> None:
    token = create_access_token("1")

    assert revoke_token(token) is True
    assert revoke_token(token) is True

    with pytest.raises(TokenRevokedError):
        decode_token(token)


def test_revoke_token_rejects_invalid_and_expired_tokens() -> None:
    with pytest.raises(TokenInvalidError):
        revoke_token("not-a-jwt")
    expired = create_access_token("1", expires_delta=timedelta(seconds=-1))
    with pytest.raises(TokenExpiredError):
        revoke_token(expired)
    assert token_store.revoked_jti_list() == []


def test_revocation_ttl_equals_remaining_token_lifetime() -> None:
    token = create_access_token("1", expires_delta=timedelta(seconds=60))
    payload = decode_token(token)
    before_ms = int(time.time() * 1000)

    revoke_token(token)

    key = f"{token_store.REVOKED_PREFIX}{payload['jti']}"
    cache = get_cache()
    assert cache.exists(key) is True
    remaining = cache.ttl(key)
    assert remaining is not None
    assert 55 < remaining <= 60
    # 值为吊销时间（毫秒时间戳）
    revoked_at = cache.get(key)
    assert isinstance(revoked_at, int)
    assert before_ms <= revoked_at <= int(time.time() * 1000)


def test_revoked_jti_auto_expires_from_cache() -> None:
    assert token_store.revoke_jti("auto-expire-jti", 0.08) is True
    assert token_store.is_jti_revoked("auto-expire-jti") is True

    time.sleep(0.12)

    assert token_store.is_jti_revoked("auto-expire-jti") is False
    assert "auto-expire-jti" not in token_store.revoked_jti_list()


def test_revoke_jti_validates_arguments() -> None:
    assert token_store.revoke_jti("already-expired", 0) is False
    assert token_store.revoke_jti("already-expired", -1) is False
    assert token_store.is_jti_revoked("already-expired") is False

    with pytest.raises(ValueError):
        token_store.revoke_jti("", 10)


def test_clear_revoked_tokens() -> None:
    token_store.revoke_jti("jti-1", 60)
    token_store.revoke_jti("jti-2", 60)
    assert sorted(token_store.revoked_jti_list()) == ["jti-1", "jti-2"]

    assert token_store.clear_revoked_tokens() == 2

    assert token_store.revoked_jti_list() == []
    assert token_store.is_jti_revoked("jti-1") is False


def test_revocation_survives_restart_via_json_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_file = tmp_path / "cache.json"
    token = create_access_token("1")
    jti = decode_token(token)["jti"]

    # 模拟第一个进程：注销后写入 JSON 文件
    first_cache = LocalCache(CacheSettings(persist=True, path=str(cache_file)))
    monkeypatch.setattr(token_store, "get_cache", lambda: first_cache)
    assert token_store.revoke_jti(jti, 60) is True
    first_cache.close()
    assert cache_file.is_file()

    # 模拟重启后的新进程：从 JSON 文件恢复吊销名单，decode_token 依然拦截该令牌
    restarted_cache = LocalCache(CacheSettings(persist=True, path=str(cache_file)))
    monkeypatch.setattr(token_store, "get_cache", lambda: restarted_cache)

    assert token_store.is_jti_revoked(jti) is True
    remaining = restarted_cache.ttl(f"{token_store.REVOKED_PREFIX}{jti}")
    assert remaining is not None and 0 < remaining <= 60
    with pytest.raises(TokenRevokedError):
        decode_token(token)


# ---------------- 鉴权接口 ----------------


async def test_session_requires_valid_access_token(client: AsyncClient) -> None:
    missing = await client.get(SESSION_URL)
    assert missing.status_code == 401
    assert missing.json()["code"] == "unauthorized"

    invalid = await client.get(SESSION_URL, headers=auth_header("not-a-jwt"))
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "invalid_token"

    refresh = create_refresh_token("1")
    wrong_type = await client.get(SESSION_URL, headers=auth_header(refresh))
    assert wrong_type.status_code == 401
    assert wrong_type.json()["code"] == "invalid_token"


async def test_session_returns_token_claims(client: AsyncClient) -> None:
    token = create_access_token("u-1", {"role": "admin", "tenant": "t-9"})

    response = await client.get(SESSION_URL, headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["sub"] == "u-1"
    assert body["type"] == "access"
    assert len(body["jti"]) == 32
    assert isinstance(body["iat"], int)
    assert isinstance(body["exp"], int)
    assert body["claims"] == {"role": "admin", "tenant": "t-9"}


async def test_logout_revokes_access_token(client: AsyncClient) -> None:
    token = create_access_token("1")
    assert (await client.get(SESSION_URL, headers=auth_header(token))).status_code == 200

    response = await client.post(LOGOUT_URL, headers=auth_header(token))

    assert response.status_code == 204
    blocked = await client.get(SESSION_URL, headers=auth_header(token))
    assert blocked.status_code == 401
    assert blocked.json()["code"] == "token_revoked"
    assert blocked.json()["message"] == "Token has been revoked"


async def test_logout_is_idempotent(client: AsyncClient) -> None:
    token = create_access_token("1")

    assert (await client.post(LOGOUT_URL, headers=auth_header(token))).status_code == 204
    assert (await client.post(LOGOUT_URL, headers=auth_header(token))).status_code == 204


async def test_logout_with_refresh_token_revokes_both(client: AsyncClient) -> None:
    access = create_access_token("1")
    refresh = create_refresh_token("1")

    response = await client.post(
        LOGOUT_URL,
        headers=auth_header(access),
        json={"refresh_token": refresh},
    )

    assert response.status_code == 204
    blocked = await client.get(SESSION_URL, headers=auth_header(access))
    assert blocked.status_code == 401
    assert blocked.json()["code"] == "token_revoked"
    with pytest.raises(TokenRevokedError):
        decode_token(refresh, expected_type=TOKEN_TYPE_REFRESH)
    assert (
        decode_token(refresh, expected_type=TOKEN_TYPE_REFRESH, check_revoked=False)["sub"] == "1"
    )


async def test_logout_does_not_revoke_other_users_refresh_token(client: AsyncClient) -> None:
    access = create_access_token("1")
    other_refresh = create_refresh_token("2")

    response = await client.post(
        LOGOUT_URL,
        headers=auth_header(access),
        json={"refresh_token": other_refresh},
    )

    assert response.status_code == 204
    assert decode_token(other_refresh, expected_type=TOKEN_TYPE_REFRESH)["sub"] == "2"


async def test_logout_ignores_invalid_refresh_token(client: AsyncClient) -> None:
    access = create_access_token("1")

    response = await client.post(
        LOGOUT_URL,
        headers=auth_header(access),
        json={"refresh_token": "garbage"},
    )

    assert response.status_code == 204
    blocked = await client.get(SESSION_URL, headers=auth_header(access))
    assert blocked.json()["code"] == "token_revoked"


async def test_logout_requires_valid_access_token(client: AsyncClient) -> None:
    missing = await client.post(LOGOUT_URL)
    assert missing.status_code == 401
    assert missing.json()["code"] == "unauthorized"

    refresh_as_access = create_refresh_token("1")
    wrong_type = await client.post(LOGOUT_URL, headers=auth_header(refresh_as_access))
    assert wrong_type.status_code == 401
    assert wrong_type.json()["code"] == "invalid_token"

    expired = create_access_token("1", expires_delta=timedelta(seconds=-1))
    expired_response = await client.post(LOGOUT_URL, headers=auth_header(expired))
    assert expired_response.status_code == 401
    assert expired_response.json()["code"] == "token_expired"

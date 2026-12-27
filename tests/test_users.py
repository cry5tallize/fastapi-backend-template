import asyncio
import time

from httpx import AsyncClient

from app.core.clock import now_ms
from app.core.security import hash_password, verify_password
from app.models.user import User

USERS_URL = "/api/v1/users"

USER_PAYLOAD = {
    "email": "alice@example.com",
    "username": "alice",
    "password": "s3cret-password",
}


def test_password_hash_and_verify() -> None:
    hashed = hash_password("s3cret-password")
    assert hashed != "s3cret-password"
    assert verify_password("s3cret-password", hashed)
    assert not verify_password("wrong-password", hashed)
    assert not verify_password("s3cret-password", "malformed")


def test_now_ms_is_13_digit_utc_millisecond_timestamp() -> None:
    before = int(time.time() * 1000)
    value = now_ms()
    after = int(time.time() * 1000)

    assert before <= value <= after
    assert len(str(value)) == 13


def test_user_time_columns_are_bigint() -> None:
    columns = User.__table__.columns

    for name in ("created_at", "updated_at"):
        column = columns[name]
        assert column.type.__class__.__name__ in {"BigInteger", "BIGINT"}
        assert column.nullable is False


async def test_create_and_get_user(client: AsyncClient) -> None:
    before = now_ms()
    response = await client.post(USERS_URL, json=USER_PAYLOAD)
    after = now_ms()
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["email"] == "alice@example.com"
    assert body["username"] == "alice"
    assert body["is_active"] is True
    assert "hashed_password" not in body
    # 时间字段为 UTC 毫秒时间戳整数
    assert isinstance(body["created_at"], int)
    assert isinstance(body["updated_at"], int)
    assert before <= body["created_at"] <= after
    assert before <= body["updated_at"] <= after
    assert len(str(body["created_at"])) == 13

    detail = await client.get(f"{USERS_URL}/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["email"] == "alice@example.com"


async def test_create_user_duplicate_email_returns_409(client: AsyncClient) -> None:
    await client.post(USERS_URL, json=USER_PAYLOAD)
    response = await client.post(
        USERS_URL,
        json={**USER_PAYLOAD, "username": "alice2"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


async def test_create_user_validation_error_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        USERS_URL,
        json={"email": "not-an-email", "username": "al", "password": "123"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert len(body["detail"]) >= 3


async def test_list_update_and_delete_user(client: AsyncClient) -> None:
    await client.post(USERS_URL, json=USER_PAYLOAD)
    await client.post(
        USERS_URL,
        json={"email": "bob@example.com", "username": "bob", "password": "another-password"},
    )

    listed = await client.get(USERS_URL, params={"offset": 0, "limit": 1})
    assert listed.status_code == 200
    assert [u["username"] for u in listed.json()] == ["alice"]

    created = (await client.get(f"{USERS_URL}/1")).json()
    await asyncio.sleep(0.02)
    updated = await client.patch(f"{USERS_URL}/1", json={"username": "alice-new"})
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["username"] == "alice-new"
    # 创建时间不变，更新时间自动刷新为更大的毫秒时间戳
    assert updated_body["created_at"] == created["created_at"]
    assert updated_body["updated_at"] > created["updated_at"]

    deleted = await client.delete(f"{USERS_URL}/1")
    assert deleted.status_code == 204

    missing = await client.get(f"{USERS_URL}/1")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"

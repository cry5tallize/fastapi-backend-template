from httpx import AsyncClient

from app.core.security import hash_password, verify_password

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


async def test_create_and_get_user(client: AsyncClient) -> None:
    response = await client.post(USERS_URL, json=USER_PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["email"] == "alice@example.com"
    assert body["username"] == "alice"
    assert body["is_active"] is True
    assert "hashed_password" not in body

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

    updated = await client.patch(f"{USERS_URL}/1", json={"username": "alice-new"})
    assert updated.status_code == 200
    assert updated.json()["username"] == "alice-new"

    deleted = await client.delete(f"{USERS_URL}/1")
    assert deleted.status_code == 204

    missing = await client.get(f"{USERS_URL}/1")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"

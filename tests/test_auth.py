from datetime import timedelta

from httpx import AsyncClient

from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_REFRESH,
    create_access_token,
    decode_token,
)

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
REFRESH_URL = "/api/v1/auth/refresh"
ME_URL = "/api/v1/auth/me"
SESSION_URL = "/api/v1/auth/session"
LOGOUT_URL = "/api/v1/auth/logout"
USERS_URL = "/api/v1/users"

REGISTER_PAYLOAD = {
    "email": "alice@example.com",
    "username": "alice",
    "password": "s3cret-password",
}


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def register_and_login(
    client: AsyncClient,
    payload: dict[str, str] | None = None,
    *,
    account: str | None = None,
) -> tuple[dict, dict]:
    """注册并登录，返回 (用户信息, 令牌对)。"""
    data = payload or REGISTER_PAYLOAD
    registered = await client.post(REGISTER_URL, json=data)
    assert registered.status_code == 201
    logged_in = await client.post(
        LOGIN_URL,
        json={"account": account or data["username"], "password": data["password"]},
    )
    assert logged_in.status_code == 200
    return registered.json(), logged_in.json()


# ---------------- 注册 ----------------


async def test_register_returns_user_without_password(client: AsyncClient) -> None:
    response = await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["email"] == "alice@example.com"
    assert body["username"] == "alice"
    assert body["is_active"] is True
    assert isinstance(body["created_at"], int)
    assert isinstance(body["updated_at"], int)
    assert "password" not in body
    assert "hashed_password" not in body


async def test_register_duplicate_email_or_username_returns_409(client: AsyncClient) -> None:
    assert (await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)).status_code == 201

    same_email = await client.post(REGISTER_URL, json={**REGISTER_PAYLOAD, "username": "alice2"})
    assert same_email.status_code == 409
    assert same_email.json()["code"] == "conflict"
    assert same_email.json()["message"] == "Email already registered"

    same_username = await client.post(
        REGISTER_URL, json={**REGISTER_PAYLOAD, "email": "alice2@example.com"}
    )
    assert same_username.status_code == 409
    assert same_username.json()["code"] == "conflict"
    assert same_username.json()["message"] == "Username already taken"


async def test_register_validation_error_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        REGISTER_URL,
        json={"email": "not-an-email", "username": "al", "password": "123"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert len(body["detail"]) >= 3


async def test_register_rejects_soft_deleted_email(client: AsyncClient) -> None:
    registered = (await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)).json()
    assert (await client.delete(f"{USERS_URL}/{registered['id']}")).status_code == 204

    response = await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


# ---------------- 登录 ----------------


async def test_login_with_username_or_email_returns_token_pair(client: AsyncClient) -> None:
    registered, tokens = await register_and_login(client)

    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 1800
    assert tokens["refresh_expires_in"] == 604800
    access_payload = decode_token(tokens["access_token"], expected_type=TOKEN_TYPE_ACCESS)
    assert access_payload["sub"] == str(registered["id"])
    assert access_payload["type"] == "access"
    assert access_payload["username"] == "alice"
    refresh_payload = decode_token(tokens["refresh_token"], expected_type=TOKEN_TYPE_REFRESH)
    assert refresh_payload["sub"] == str(registered["id"])
    assert refresh_payload["type"] == "refresh"

    # 支持用邮箱登录（允许首尾空白）
    by_email = await client.post(
        LOGIN_URL,
        json={"account": " alice@example.com ", "password": REGISTER_PAYLOAD["password"]},
    )
    assert by_email.status_code == 200
    assert decode_token(by_email.json()["access_token"])["sub"] == str(registered["id"])


async def test_login_with_wrong_password_or_unknown_account_returns_401(
    client: AsyncClient,
) -> None:
    await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)

    wrong_password = await client.post(
        LOGIN_URL, json={"account": "alice", "password": "wrong-password"}
    )
    assert wrong_password.status_code == 401
    assert wrong_password.json()["code"] == "invalid_credentials"

    unknown_account = await client.post(
        LOGIN_URL, json={"account": "nobody", "password": REGISTER_PAYLOAD["password"]}
    )
    assert unknown_account.status_code == 401
    assert unknown_account.json()["code"] == "invalid_credentials"
    # 两种情况返回相同的提示，避免泄露账号是否存在
    assert wrong_password.json()["message"] == unknown_account.json()["message"]


async def test_login_inactive_user_returns_403(client: AsyncClient) -> None:
    registered = (await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)).json()
    patched = await client.patch(f"{USERS_URL}/{registered['id']}", json={"is_active": False})
    assert patched.status_code == 200

    response = await client.post(
        LOGIN_URL, json={"account": "alice", "password": REGISTER_PAYLOAD["password"]}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


async def test_login_soft_deleted_user_returns_401(client: AsyncClient) -> None:
    registered = (await client.post(REGISTER_URL, json=REGISTER_PAYLOAD)).json()
    assert (await client.delete(f"{USERS_URL}/{registered['id']}")).status_code == 204

    response = await client.post(
        LOGIN_URL, json={"account": "alice", "password": REGISTER_PAYLOAD["password"]}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"


# ---------------- 当前用户 /me ----------------


async def test_me_returns_current_user(client: AsyncClient) -> None:
    registered, tokens = await register_and_login(client)

    response = await client.get(ME_URL, headers=auth_header(tokens["access_token"]))

    assert response.status_code == 200
    body = response.json()
    assert body == registered
    assert "hashed_password" not in body


async def test_me_rejects_missing_invalid_and_wrong_type_tokens(client: AsyncClient) -> None:
    missing = await client.get(ME_URL)
    assert missing.status_code == 401
    assert missing.json()["code"] == "unauthorized"

    invalid = await client.get(ME_URL, headers=auth_header("not-a-jwt"))
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "invalid_token"

    _, tokens = await register_and_login(client)
    refresh_as_access = await client.get(ME_URL, headers=auth_header(tokens["refresh_token"]))
    assert refresh_as_access.status_code == 401
    assert refresh_as_access.json()["code"] == "invalid_token"

    expired = create_access_token("1", expires_delta=timedelta(seconds=-1))
    expired_response = await client.get(ME_URL, headers=auth_header(expired))
    assert expired_response.status_code == 401
    assert expired_response.json()["code"] == "token_expired"


async def test_me_rejects_token_of_unknown_or_inactive_or_deleted_user(
    client: AsyncClient,
) -> None:
    registered, tokens = await register_and_login(client)
    user_id = registered["id"]

    unknown_sub = await client.get(ME_URL, headers=auth_header(create_access_token(999)))
    assert unknown_sub.status_code == 401
    assert unknown_sub.json()["code"] == "invalid_token"

    non_numeric_sub = await client.get(ME_URL, headers=auth_header(create_access_token("abc")))
    assert non_numeric_sub.status_code == 401
    assert non_numeric_sub.json()["code"] == "invalid_token"

    await client.patch(f"{USERS_URL}/{user_id}", json={"is_active": False})
    inactive = await client.get(ME_URL, headers=auth_header(tokens["access_token"]))
    assert inactive.status_code == 403
    assert inactive.json()["code"] == "forbidden"

    await client.patch(f"{USERS_URL}/{user_id}", json={"is_active": True})
    assert (await client.delete(f"{USERS_URL}/{user_id}")).status_code == 204
    deleted = await client.get(ME_URL, headers=auth_header(tokens["access_token"]))
    assert deleted.status_code == 401
    assert deleted.json()["code"] == "invalid_token"


# ---------------- 刷新令牌 ----------------


async def test_refresh_rotates_tokens_and_revokes_old_refresh_token(client: AsyncClient) -> None:
    registered, first = await register_and_login(client)

    refreshed = await client.post(REFRESH_URL, json={"refresh_token": first["refresh_token"]})
    assert refreshed.status_code == 200
    second = refreshed.json()
    assert second["access_token"] != first["access_token"]
    assert second["refresh_token"] != first["refresh_token"]
    assert second["token_type"] == "bearer"
    assert second["expires_in"] == 1800
    assert second["refresh_expires_in"] == 604800

    me = await client.get(ME_URL, headers=auth_header(second["access_token"]))
    assert me.status_code == 200
    assert me.json()["id"] == registered["id"]

    # 旧刷新令牌已被轮换吊销，重复使用返回 401 token_revoked
    replay = await client.post(REFRESH_URL, json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401
    assert replay.json()["code"] == "token_revoked"

    # 新刷新令牌仍可继续轮换
    third = await client.post(REFRESH_URL, json={"refresh_token": second["refresh_token"]})
    assert third.status_code == 200
    assert third.json()["refresh_token"] != second["refresh_token"]


async def test_refresh_rejects_invalid_access_and_revoked_tokens(client: AsyncClient) -> None:
    _, tokens = await register_and_login(client)

    garbage = await client.post(REFRESH_URL, json={"refresh_token": "not-a-jwt"})
    assert garbage.status_code == 401
    assert garbage.json()["code"] == "invalid_token"

    # 访问令牌不能用于刷新
    access_as_refresh = await client.post(
        REFRESH_URL, json={"refresh_token": tokens["access_token"]}
    )
    assert access_as_refresh.status_code == 401
    assert access_as_refresh.json()["code"] == "invalid_token"

    # 注销后刷新令牌失效
    assert (
        await client.post(
            LOGOUT_URL,
            headers=auth_header(tokens["access_token"]),
            json={"refresh_token": tokens["refresh_token"]},
        )
    ).status_code == 204
    revoked = await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    assert revoked.status_code == 401
    assert revoked.json()["code"] == "token_revoked"


async def test_refresh_rejects_inactive_or_deleted_user(client: AsyncClient) -> None:
    registered, tokens = await register_and_login(client)
    user_id = registered["id"]

    await client.patch(f"{USERS_URL}/{user_id}", json={"is_active": False})
    inactive = await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    assert inactive.status_code == 403
    assert inactive.json()["code"] == "forbidden"

    await client.patch(f"{USERS_URL}/{user_id}", json={"is_active": True})
    assert (await client.delete(f"{USERS_URL}/{user_id}")).status_code == 204
    deleted = await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    assert deleted.status_code == 401
    assert deleted.json()["code"] == "invalid_token"


# ---------------- 完整流程：注册 -> 登录 -> 访问 -> 注销 ----------------


async def test_register_login_me_logout_flow(client: AsyncClient) -> None:
    registered, tokens = await register_and_login(client)
    headers = auth_header(tokens["access_token"])

    me = await client.get(ME_URL, headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "alice"

    session = await client.get(SESSION_URL, headers=headers)
    assert session.status_code == 200
    assert session.json()["sub"] == str(registered["id"])
    assert session.json()["claims"] == {"username": "alice"}

    logged_out = await client.post(
        LOGOUT_URL,
        headers=headers,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logged_out.status_code == 204

    # 访问令牌被吊销
    blocked_me = await client.get(ME_URL, headers=headers)
    assert blocked_me.status_code == 401
    assert blocked_me.json()["code"] == "token_revoked"

    # 刷新令牌同样被吊销
    blocked_refresh = await client.post(
        REFRESH_URL, json={"refresh_token": tokens["refresh_token"]}
    )
    assert blocked_refresh.status_code == 401
    assert blocked_refresh.json()["code"] == "token_revoked"

    # 重复注销幂等
    assert (await client.post(LOGOUT_URL, headers=headers)).status_code == 204


async def test_auth_routes_are_exported_in_openapi_schema() -> None:
    from app.main import app

    schema = app.openapi()
    for path in (REGISTER_URL, LOGIN_URL, REFRESH_URL, ME_URL, SESSION_URL, LOGOUT_URL):
        assert path in schema["paths"]
    assert "TokenPair" in schema["components"]["schemas"]
    assert "RegisterRequest" in schema["components"]["schemas"]
    assert "LoginRequest" in schema["components"]["schemas"]
    # /me 需要 Bearer 访问令牌
    assert schema["paths"][ME_URL]["get"]["security"] == [{"HTTPBearer": []}]
    # 注册与登录为公开接口
    assert "security" not in schema["paths"][REGISTER_URL]["post"]
    assert "security" not in schema["paths"][LOGIN_URL]["post"]

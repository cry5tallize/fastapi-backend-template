import os
import time
from datetime import timedelta

import pytest

from app.core.config import JWTSettings, SecuritySettings, Settings
from app.core.exceptions import AppError, TokenExpiredError, TokenInvalidError, UnauthorizedError
from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.utils.jwt import (
    JWTExpiredError,
    JWTInvalidError,
    decode_jwt,
    encode_jwt,
)

SECRET = "jwt-test-secret-0123456789abcdef0123456789abcdef"
SECRET_64 = SECRET + "-0123456789abcdef0123456789abcdef-0123456789ab"
SHORT = timedelta(minutes=5)


@pytest.fixture(autouse=True)
def clean_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("APP_"):
            monkeypatch.delenv(key, raising=False)


def make_settings(
    *,
    secret_key: str = "app-jwt-secret-0123456789abcdef0123456789abcdef",
    access_minutes: int = 30,
    refresh_days: int = 7,
    issuer: str | None = "fastapi-demo",
    algorithm: str = "HS256",
) -> Settings:
    return Settings(
        security=SecuritySettings(
            jwt=JWTSettings(
                secret_key=secret_key,
                algorithm=algorithm,  # type: ignore[arg-type]
                access_token_expire_minutes=access_minutes,
                refresh_token_expire_days=refresh_days,
                issuer=issuer,
            )
        )
    )


# ---------------- 低层工具 app.utils.jwt ----------------


def test_encode_and_decode_jwt_roundtrip() -> None:
    token = encode_jwt({"sub": "42", "role": "admin"}, SECRET, expires_in=SHORT, issuer="issuer-a")

    assert isinstance(token, str)
    assert token.count(".") == 2
    payload = decode_jwt(token, SECRET, algorithms=["HS256"], issuer="issuer-a")
    assert payload["sub"] == "42"
    assert payload["role"] == "admin"
    assert payload["iss"] == "issuer-a"
    assert payload["exp"] - payload["iat"] == 300


def test_encode_jwt_keeps_explicit_claims() -> None:
    token = encode_jwt({"sub": "u1", "iat": 1_700_000_000, "iss": "custom"}, SECRET)

    payload = decode_jwt(token, SECRET)
    assert payload["iat"] == 1_700_000_000
    assert payload["iss"] == "custom"


def test_decode_jwt_expired_token() -> None:
    token = encode_jwt({"sub": "u1"}, SECRET, expires_in=timedelta(seconds=-1))

    with pytest.raises(JWTExpiredError):
        decode_jwt(token, SECRET)
    # 关闭过期校验时可以解析出过期 token
    payload = decode_jwt(token, SECRET, verify_exp=False)
    assert payload["sub"] == "u1"


def test_decode_jwt_invalid_signature_or_format() -> None:
    token = encode_jwt({"sub": "u1"}, SECRET)

    with pytest.raises(JWTInvalidError):
        decode_jwt(token, "wrong-secret-0123456789abcdef0123456789abcdef")
    with pytest.raises(JWTInvalidError):
        decode_jwt("not.a.jwt", SECRET)
    with pytest.raises(JWTInvalidError):
        decode_jwt(token[:-2] + "xx", SECRET)


def test_decode_jwt_rejects_unexpected_algorithm() -> None:
    token = encode_jwt({"sub": "u1"}, SECRET_64, algorithm="HS512")

    with pytest.raises(JWTInvalidError):
        decode_jwt(token, SECRET_64, algorithms=["HS256"])
    assert decode_jwt(token, SECRET_64, algorithms=["HS512"])["sub"] == "u1"


def test_decode_jwt_issuer_audience_and_required_claims() -> None:
    token = encode_jwt({"sub": "u1"}, SECRET, issuer="issuer-a", audience="api-a")

    with pytest.raises(JWTInvalidError):
        decode_jwt(token, SECRET, issuer="issuer-b")
    with pytest.raises(JWTInvalidError):
        decode_jwt(token, SECRET, audience="api-b")
    assert decode_jwt(token, SECRET, issuer="issuer-a", audience="api-a")["sub"] == "u1"

    with pytest.raises(JWTInvalidError):
        decode_jwt(encode_jwt({"sub": "u1"}, SECRET), SECRET, require=["sub", "exp"])


# ---------------- 应用级封装 app.core.security ----------------


def test_create_and_decode_access_token() -> None:
    settings = make_settings(access_minutes=30)
    before = int(time.time())

    token = create_access_token("1001", {"role": "admin", "username": "alice"}, settings=settings)
    payload = decode_token(token, expected_type=TOKEN_TYPE_ACCESS, settings=settings)

    assert payload["sub"] == "1001"
    assert payload["type"] == "access"
    assert payload["role"] == "admin"
    assert payload["username"] == "alice"
    assert payload["iss"] == "fastapi-demo"
    assert len(payload["jti"]) == 32
    assert payload["exp"] - payload["iat"] == 30 * 60
    assert payload["iat"] >= before - 1
    assert isinstance(payload["iat"], int)
    assert isinstance(payload["exp"], int)


def test_create_and_decode_refresh_token() -> None:
    settings = make_settings(refresh_days=7)
    token = create_refresh_token(42, settings=settings)

    payload = decode_token(token, expected_type=TOKEN_TYPE_REFRESH, settings=settings)
    assert payload["sub"] == "42"
    assert payload["type"] == "refresh"
    assert payload["exp"] - payload["iat"] == 7 * 86_400


def test_token_type_mismatch_raises_invalid_token() -> None:
    settings = make_settings()
    access_token = create_access_token("u1", settings=settings)
    refresh_token = create_refresh_token("u1", settings=settings)

    with pytest.raises(TokenInvalidError):
        decode_token(access_token, expected_type=TOKEN_TYPE_REFRESH, settings=settings)
    with pytest.raises(TokenInvalidError):
        decode_token(refresh_token, expected_type=TOKEN_TYPE_ACCESS, settings=settings)
    # 不限制类型时两者都可解析
    assert decode_token(refresh_token, settings=settings)["type"] == "refresh"


def test_extra_claims_cannot_override_reserved_claims() -> None:
    settings = make_settings()
    token = create_access_token(
        "real-subject",
        {
            "sub": "hacked",
            "type": "refresh",
            "exp": 1,
            "iss": "evil",
            "jti": "fixed",
            "custom": "ok",
        },
        settings=settings,
    )

    payload = decode_token(token, expected_type=TOKEN_TYPE_ACCESS, settings=settings)
    assert payload["sub"] == "real-subject"
    assert payload["type"] == "access"
    assert payload["iss"] == "fastapi-demo"
    assert payload["jti"] != "fixed"
    assert payload["exp"] > int(time.time())
    assert payload["custom"] == "ok"


def test_expired_access_token_raises_token_expired() -> None:
    settings = make_settings()
    token = create_access_token("u1", settings=settings, expires_delta=timedelta(seconds=-1))

    with pytest.raises(TokenExpiredError) as exc_info:
        decode_token(token, settings=settings)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "token_expired"
    assert isinstance(exc_info.value, UnauthorizedError)
    assert isinstance(exc_info.value, AppError)


def test_invalid_tokens_raise_token_invalid() -> None:
    settings = make_settings()
    token = create_access_token("u1", settings=settings)

    with pytest.raises(TokenInvalidError):
        decode_token(token[:-2] + "xx", settings=settings)
    with pytest.raises(TokenInvalidError):
        decode_token("garbage", settings=settings)
    # 换密钥后签名校验失败
    other = make_settings(secret_key="another-app-secret-0123456789abcdef0123456789")
    with pytest.raises(TokenInvalidError):
        decode_token(token, settings=other)


def test_issuer_is_verified_when_configured() -> None:
    settings = make_settings(issuer="issuer-a")
    token = create_access_token("u1", settings=settings)

    with pytest.raises(TokenInvalidError):
        decode_token(token, settings=make_settings(issuer="issuer-b"))


def test_hs512_algorithm_from_settings() -> None:
    settings = make_settings(algorithm="HS512", secret_key=SECRET_64)
    token = create_access_token("u1", settings=settings)

    payload = decode_token(token, settings=settings)
    assert payload["sub"] == "u1"

"""应用级安全工具：密码哈希、JWT 签发/校验、对称加解密（默认读取 YAML 配置中的密钥）。"""

import hashlib
import hmac
import secrets
import time
import uuid
from datetime import timedelta
from typing import Any

from app.core import token_store
from app.core.config import SecuritySettings, Settings, get_settings
from app.core.exceptions import TokenExpiredError, TokenInvalidError, TokenRevokedError
from app.utils import crypto
from app.utils import jwt as jwt_utils

_ALGORITHM = "sha256"
_ITERATIONS = 600_000

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"
# 由系统生成的声明，不允许通过 extra_claims 覆盖
_RESERVED_JWT_CLAIMS = {"sub", "exp", "iat", "nbf", "iss", "aud", "jti", "type"}

__all__ = [
    "TOKEN_TYPE_ACCESS",
    "TOKEN_TYPE_REFRESH",
    "create_access_token",
    "create_refresh_token",
    "decode_token",
    "decrypt_text",
    "encrypt_text",
    "hash_password",
    "revoke_token",
    "verify_password",
]


def _resolve_security(settings: Settings | None) -> SecuritySettings:
    return (settings or get_settings()).security


def hash_password(password: str) -> str:
    """使用 PBKDF2-HMAC-SHA256 加盐哈希密码，无需额外依赖。"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        _ALGORITHM, password.encode("utf-8"), bytes.fromhex(salt), _ITERATIONS
    ).hex()
    return f"pbkdf2_{_ALGORITHM}${_ITERATIONS}${salt}${digest}"


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        scheme, iterations, salt, expected = hashed_password.split("$")
        _, algorithm = scheme.split("_", 1)
        digest = hashlib.pbkdf2_hmac(
            algorithm, password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        ).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def _build_claims(
    subject: str | int,
    token_type: str,
    extra_claims: dict[str, Any] | None,
) -> dict[str, Any]:
    claims = {
        key: value for key, value in (extra_claims or {}).items() if key not in _RESERVED_JWT_CLAIMS
    }
    claims.update(
        {
            "sub": str(subject),
            "jti": uuid.uuid4().hex,
            "type": token_type,
        }
    )
    return claims


def create_access_token(
    subject: str | int,
    extra_claims: dict[str, Any] | None = None,
    *,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """签发访问令牌：sub=用户标识，type=access，默认有效期取 security.jwt 配置。"""
    security = _resolve_security(settings).jwt
    expires_in = expires_delta or timedelta(minutes=security.access_token_expire_minutes)
    return jwt_utils.encode_jwt(
        _build_claims(subject, TOKEN_TYPE_ACCESS, extra_claims),
        security.secret_key.get_secret_value(),
        algorithm=security.algorithm,
        expires_in=expires_in,
        issuer=security.issuer,
    )


def create_refresh_token(
    subject: str | int,
    extra_claims: dict[str, Any] | None = None,
    *,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """签发刷新令牌：sub=用户标识，type=refresh，默认有效期取 security.jwt 配置。"""
    security = _resolve_security(settings).jwt
    expires_in = expires_delta or timedelta(days=security.refresh_token_expire_days)
    return jwt_utils.encode_jwt(
        _build_claims(subject, TOKEN_TYPE_REFRESH, extra_claims),
        security.secret_key.get_secret_value(),
        algorithm=security.algorithm,
        expires_in=expires_in,
        issuer=security.issuer,
    )


def decode_token(
    token: str,
    *,
    expected_type: str | None = None,
    settings: Settings | None = None,
    check_revoked: bool = True,
) -> dict[str, Any]:
    """校验并解析 JWT，返回 payload。

    - 过期抛 TokenExpiredError（HTTP 401）
    - 非法/签名错误/缺少 jti/类型不符抛 TokenInvalidError（HTTP 401）
    - 已注销（jti 在吊销名单中）抛 TokenRevokedError（HTTP 401）
    - expected_type 可传 "access" / "refresh" 限制令牌用途，防止刷新令牌被当作访问令牌使用
    - check_revoked=False 时不检查吊销名单（仅内部注销、刷新流程在明确校验后使用）
    """
    security = _resolve_security(settings).jwt
    try:
        payload = jwt_utils.decode_jwt(
            token,
            security.secret_key.get_secret_value(),
            algorithms=[security.algorithm],
            issuer=security.issuer,
            require=["sub", "iat", "exp", "jti"],
        )
    except jwt_utils.JWTExpiredError as exc:
        raise TokenExpiredError("Token has expired") from exc
    except jwt_utils.JWTInvalidError as exc:
        raise TokenInvalidError("Invalid token") from exc

    if expected_type is not None and payload.get("type") != expected_type:
        raise TokenInvalidError("Invalid token type")

    if check_revoked and token_store.is_jti_revoked(payload["jti"]):
        raise TokenRevokedError("Token has been revoked")
    return payload


def revoke_token(
    token: str,
    *,
    expected_type: str | None = None,
    settings: Settings | None = None,
) -> bool:
    """注销 JWT：把其唯一 ID（jti）写入吊销名单，TTL 设为令牌剩余有效期。

    - 先校验签名、有效期与类型，非法令牌抛出与 decode_token 相同的异常
    - 已过期或剩余有效期不足 1 毫秒的令牌无需吊销，返回 False
    - 重复注销同一令牌是幂等的（不会因已吊销而报错），返回 True
    """
    payload = decode_token(
        token,
        expected_type=expected_type,
        settings=settings,
        check_revoked=False,
    )
    ttl_seconds = float(payload["exp"]) - time.time()
    return token_store.revoke_jti(payload["jti"], ttl_seconds)


def encrypt_text(plaintext: str, *, settings: Settings | None = None) -> str:
    """使用配置中的 security.crypto.secret_key 加密字符串（AES-256-GCM）。"""
    secret = _resolve_security(settings).crypto.secret_key.get_secret_value()
    return crypto.encrypt_text(plaintext, secret)


def decrypt_text(token: str, *, settings: Settings | None = None) -> str:
    """使用配置中的 security.crypto.secret_key 解密；失败抛出 DecryptionError。"""
    secret = _resolve_security(settings).crypto.secret_key.get_secret_value()
    return crypto.decrypt_text(token, secret)

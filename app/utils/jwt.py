"""JWT 编解码低层工具（基于 PyJWT），密钥与有效期由调用方显式传入。

应用级封装（读取 YAML 中的 security.jwt 配置、区分 access / refresh token）见
``app.core.security``。
"""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt as pyjwt
from jwt.exceptions import ExpiredSignatureError
from jwt.exceptions import InvalidTokenError as _PyJWTInvalidTokenError

__all__ = [
    "JWTError",
    "JWTExpiredError",
    "JWTInvalidError",
    "decode_jwt",
    "encode_jwt",
]


class JWTError(ValueError):
    """JWT 编解码异常基类。"""


class JWTExpiredError(JWTError):
    """JWT 已过期（exp 校验失败）。"""


class JWTInvalidError(JWTError):
    """JWT 非法：签名错误、格式错误、缺少必需声明等。"""


def encode_jwt(
    payload: dict[str, Any],
    secret: str,
    *,
    algorithm: str = "HS256",
    expires_in: timedelta | None = None,
    issuer: str | None = None,
    audience: str | None = None,
    headers: dict[str, Any] | None = None,
) -> str:
    """签发 JWT。

    - 自动补充 iat（签发时间）；传入 expires_in 时补充 exp
    - 传入 issuer / audience 时补充 iss / aud
    - 标准时间声明按 RFC 7519 使用「秒」精度，与各语言 JWT 库互通
    - payload 中已显式给出的声明不会被覆盖
    """
    now = datetime.now(UTC)
    claims: dict[str, Any] = dict(payload)
    claims.setdefault("iat", now)
    if expires_in is not None:
        claims.setdefault("exp", now + expires_in)
    if issuer is not None:
        claims.setdefault("iss", issuer)
    if audience is not None:
        claims.setdefault("aud", audience)
    return pyjwt.encode(claims, secret, algorithm=algorithm, headers=headers)


def decode_jwt(
    token: str,
    secret: str,
    *,
    algorithms: Iterable[str] = ("HS256",),
    issuer: str | None = None,
    audience: str | None = None,
    verify_exp: bool = True,
    require: Iterable[str] | None = None,
) -> dict[str, Any]:
    """校验并解析 JWT，返回 payload 字典。

    - 过期抛 JWTExpiredError；签名/格式/声明校验失败抛 JWTInvalidError
    - algorithms 明确指定允许的算法列表，避免算法混淆攻击
    - require 指定必须存在的声明，例如 ["exp", "iat", "sub"]
    """
    options: dict[str, Any] = {
        "verify_exp": verify_exp,
        "verify_iss": issuer is not None,
        "verify_aud": audience is not None,
    }
    if require is not None:
        options["require"] = list(require)
    try:
        return pyjwt.decode(
            token,
            secret,
            algorithms=list(algorithms),
            issuer=issuer,
            audience=audience,
            options=options,
        )
    except ExpiredSignatureError as exc:
        raise JWTExpiredError("Token has expired") from exc
    except _PyJWTInvalidTokenError as exc:
        raise JWTInvalidError(str(exc)) from exc

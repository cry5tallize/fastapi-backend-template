import hashlib
import hmac
import secrets

_ALGORITHM = "sha256"
_ITERATIONS = 600_000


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

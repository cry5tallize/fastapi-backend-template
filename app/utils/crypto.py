"""对称加解密工具：AES-256-GCM（认证加密，密文被篡改会解密失败）。

- 密钥：任意字符串经 SHA-256 派生为 32 字节密钥
- 输出：URL-safe Base64 字符串，格式为 base64(nonce[12] + ciphertext + tag)
- 每次加密使用随机 nonce，相同明文得到不同密文

本模块为纯函数版（密钥显式传入）；使用 YAML 配置中密钥的应用级封装见
``app.core.security.encrypt_text`` / ``decrypt_text``。
"""

import base64
import hashlib
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_SIZE = 12

__all__ = [
    "DecryptionError",
    "decrypt_bytes",
    "decrypt_text",
    "encrypt_bytes",
    "encrypt_text",
    "generate_secret_key",
]


class DecryptionError(ValueError):
    """解密失败：密文被篡改、密钥错误或格式非法。"""


def _derive_key(secret: str | bytes) -> bytes:
    data = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
    if not data:
        raise ValueError("Secret key must not be empty")
    return hashlib.sha256(data).digest()


def generate_secret_key(nbytes: int = 32) -> str:
    """生成随机密钥字符串（默认 32 字节随机数的 URL-safe Base64 表示）。"""
    if nbytes <= 0:
        raise ValueError("nbytes must be positive")
    return secrets.token_urlsafe(nbytes)


def encrypt_bytes(data: bytes, secret: str | bytes) -> str:
    """加密 bytes，返回 URL-safe Base64 密文（不含 = 填充）。"""
    nonce = os.urandom(_NONCE_SIZE)
    ciphertext = AESGCM(_derive_key(secret)).encrypt(nonce, data, None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii").rstrip("=")


def decrypt_bytes(token: str, secret: str | bytes) -> bytes:
    """解密 encrypt_bytes 生成的密文，失败统一抛出 DecryptionError。"""
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        nonce, ciphertext = raw[:_NONCE_SIZE], raw[_NONCE_SIZE:]
        if len(nonce) != _NONCE_SIZE:
            raise ValueError("Ciphertext too short")
        return AESGCM(_derive_key(secret)).decrypt(nonce, ciphertext, None)
    except (ValueError, InvalidTag) as exc:
        raise DecryptionError("Failed to decrypt data") from exc


def encrypt_text(text: str, secret: str | bytes, encoding: str = "utf-8") -> str:
    """加密字符串（支持中文等 Unicode），返回 URL-safe Base64 密文。"""
    return encrypt_bytes(text.encode(encoding), secret)


def decrypt_text(token: str, secret: str | bytes, encoding: str = "utf-8") -> str:
    """解密为字符串，失败统一抛出 DecryptionError。"""
    try:
        return decrypt_bytes(token, secret).decode(encoding)
    except UnicodeDecodeError as exc:
        raise DecryptionError("Failed to decode decrypted data") from exc

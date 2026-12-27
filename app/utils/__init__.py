"""通用工具函数集合（纯函数、无全局状态）。

- time：毫秒时间戳与 datetime 互转、格式化、解析、当天起止时间
- encoding：Base64 / URL-safe Base64 编解码、哈希摘要、HMAC
- crypto：AES-256-GCM 对称加解密、密钥生成
- jwt：JWT 编解码（低层工具，密钥显式传入；应用级封装见 app.core.security）
- mask：敏感信息脱敏（通用字符串、邮箱、手机号）
"""

from app.utils.crypto import (
    DecryptionError,
    decrypt_bytes,
    decrypt_text,
    encrypt_bytes,
    encrypt_text,
    generate_secret_key,
)
from app.utils.encoding import (
    base64_decode,
    base64_decode_text,
    base64_encode,
    hash_digest,
    hmac_sha256,
)
from app.utils.jwt import (
    JWTError,
    JWTExpiredError,
    JWTInvalidError,
    decode_jwt,
    encode_jwt,
)
from app.utils.mask import mask, mask_email, mask_phone
from app.utils.time import (
    DEFAULT_DATETIME_FORMAT,
    datetime_to_ms,
    end_of_day_ms,
    format_datetime,
    format_iso,
    format_ms,
    ms_to_datetime,
    now_ms,
    parse_ms,
    start_of_day_ms,
)

__all__ = [
    "DEFAULT_DATETIME_FORMAT",
    "DecryptionError",
    "JWTError",
    "JWTExpiredError",
    "JWTInvalidError",
    "base64_decode",
    "base64_decode_text",
    "base64_encode",
    "datetime_to_ms",
    "decode_jwt",
    "decrypt_bytes",
    "decrypt_text",
    "encode_jwt",
    "encrypt_bytes",
    "encrypt_text",
    "end_of_day_ms",
    "format_datetime",
    "format_iso",
    "format_ms",
    "generate_secret_key",
    "hash_digest",
    "hmac_sha256",
    "mask",
    "mask_email",
    "mask_phone",
    "ms_to_datetime",
    "now_ms",
    "parse_ms",
    "start_of_day_ms",
]

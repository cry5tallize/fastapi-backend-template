"""编解码与摘要工具：Base64（标准 / URL-safe）、哈希摘要、HMAC。"""

import base64
import binascii
import hashlib
import hmac

__all__ = [
    "base64_decode",
    "base64_decode_text",
    "base64_encode",
    "hash_digest",
    "hmac_sha256",
]


def _to_bytes(data: str | bytes, encoding: str = "utf-8") -> bytes:
    return data.encode(encoding) if isinstance(data, str) else bytes(data)


def base64_encode(data: str | bytes, *, urlsafe: bool = False) -> str:
    """Base64 编码为 ASCII 字符串；urlsafe=True 时使用 -_ 字符集（适合放进 URL / token）。"""
    raw = _to_bytes(data)
    encoded = base64.urlsafe_b64encode(raw) if urlsafe else base64.b64encode(raw)
    return encoded.decode("ascii")


def base64_decode(data: str | bytes, *, urlsafe: bool = False) -> bytes:
    """Base64 解码为 bytes；自动兼容缺失的 = 填充，非法输入抛出 ValueError。"""
    raw = _to_bytes(data).strip()
    # 去掉换行等空白后补全填充
    raw += b"=" * (-len(raw) % 4)
    try:
        # urlsafe 时通过 altchars 指定 -_ 字符集，并统一开启 validate 拒绝非法字符
        return base64.b64decode(raw, altchars=b"-_" if urlsafe else None, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 data") from exc


def base64_decode_text(data: str | bytes, *, urlsafe: bool = False, encoding: str = "utf-8") -> str:
    """Base64 解码并按 encoding 还原为字符串。"""
    return base64_decode(data, urlsafe=urlsafe).decode(encoding)


def hash_digest(data: str | bytes, algorithm: str = "sha256") -> str:
    """计算哈希摘要的十六进制字符串，支持 hashlib 支持的算法名（md5/sha1/sha256/sha512 等）。"""
    try:
        hasher = hashlib.new(algorithm)
    except ValueError as exc:
        raise ValueError(f"Unsupported hash algorithm: {algorithm}") from exc
    hasher.update(_to_bytes(data))
    return hasher.hexdigest()


def hmac_sha256(key: str | bytes, data: str | bytes) -> str:
    """HMAC-SHA256 签名（十六进制字符串），常用于回调验签。"""
    return hmac.new(_to_bytes(key), _to_bytes(data), hashlib.sha256).hexdigest()

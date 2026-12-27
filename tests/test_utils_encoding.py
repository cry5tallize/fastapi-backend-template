import pytest

from app.utils.encoding import (
    base64_decode,
    base64_decode_text,
    base64_encode,
    hash_digest,
    hmac_sha256,
)
from app.utils.mask import mask, mask_email, mask_phone


def test_base64_standard_roundtrip() -> None:
    assert base64_encode("hello") == "aGVsbG8="
    assert base64_decode_text("aGVsbG8=") == "hello"
    assert base64_decode("aGVsbG8=") == b"hello"

    text = "你好 FastAPI 🚀"
    encoded = base64_encode(text)
    assert base64_decode_text(encoded) == text
    # 省略 = 填充也能解码
    assert base64_decode_text(encoded.rstrip("=")) == text


def test_base64_urlsafe_uses_url_safe_alphabet() -> None:
    raw = bytes([0xFB, 0xFF, 0xFE])
    standard = base64_encode(raw)
    urlsafe = base64_encode(raw, urlsafe=True)

    assert standard == "+//+"
    assert urlsafe == "-__-"
    assert base64_decode(urlsafe, urlsafe=True) == raw
    assert "+" not in urlsafe and "/" not in urlsafe


def test_base64_decode_invalid_raises_value_error() -> None:
    with pytest.raises(ValueError):
        base64_decode("not valid base64***")
    with pytest.raises(ValueError):
        base64_decode("!!!", urlsafe=True)


def test_hash_digest_known_vectors() -> None:
    assert (
        hash_digest("hello", "sha256")
        == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )
    assert hash_digest(b"hello", "md5") == "5d41402abc4b2a76b9719d911017c592"
    assert hash_digest("hello", "sha512")[:16] == "9b71d224bd62f378"
    # 字符串与 UTF-8 bytes 结果一致
    assert hash_digest("中文") == hash_digest("中文".encode())


def test_hash_digest_unsupported_algorithm() -> None:
    with pytest.raises(ValueError):
        hash_digest("hello", "not-a-real-algorithm")


def test_hmac_sha256_matches_rfc4231_vector() -> None:
    key = bytes([0x0B] * 20)
    # RFC 4231 Test Case 1
    assert (
        hmac_sha256(key, "Hi There")
        == "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"
    )
    # 字符串密钥与 bytes 密钥结果一致
    assert hmac_sha256("secret", "payload") == hmac_sha256(b"secret", b"payload")


def test_mask_keeps_prefix_and_suffix() -> None:
    assert mask("13800138000", keep_start=3, keep_end=4) == "138****8000"
    assert mask("abcdef", keep_start=2) == "ab****"
    assert mask("abcdef", keep_end=2) == "****ef"
    assert mask("abcdef") == "******"
    assert mask("abc", keep_start=5) == "abc"  # 无需隐藏时原样返回
    assert mask("13900001111", keep_start=3, keep_end=4, mask_char="#") == "139####1111"


def test_mask_validates_arguments() -> None:
    with pytest.raises(ValueError):
        mask("abc", keep_start=-1)
    with pytest.raises(ValueError):
        mask("abc", keep_end=-1)
    with pytest.raises(ValueError):
        mask("abc", mask_char="**")


def test_mask_email() -> None:
    assert mask_email("alice@example.com") == "a****@example.com"
    assert mask_email("a@example.com") == "*@example.com"
    assert mask_email("not-an-email") == "************"
    assert mask_email("") == ""


def test_mask_phone() -> None:
    assert mask_phone("13800138000") == "138****8000"
    assert mask_phone(" 13800138000 ") == "138****8000"
    assert mask_phone("12345") == "*****"

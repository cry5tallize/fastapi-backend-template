import os

import pytest

from app.core.config import CryptoSettings, SecuritySettings, Settings, dump_settings
from app.core.security import decrypt_text as app_decrypt_text
from app.core.security import encrypt_text as app_encrypt_text
from app.utils.crypto import (
    DecryptionError,
    decrypt_bytes,
    decrypt_text,
    encrypt_bytes,
    encrypt_text,
    generate_secret_key,
)

SECRET = "test-secret-key"


@pytest.fixture(autouse=True)
def clean_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("APP_"):
            monkeypatch.delenv(key, raising=False)


def test_encrypt_and_decrypt_text_roundtrip() -> None:
    for plaintext in ("hello", "你好，世界", "emoji 🚀 line1\nline2", ""):
        token = encrypt_text(plaintext, SECRET)
        assert token != plaintext
        assert decrypt_text(token, SECRET) == plaintext


def test_encrypt_is_randomized_but_decrypts_the_same() -> None:
    first = encrypt_text("same plaintext", SECRET)
    second = encrypt_text("same plaintext", SECRET)
    assert first != second
    assert decrypt_text(first, SECRET) == decrypt_text(second, SECRET) == "same plaintext"


def test_ciphertext_is_url_safe_without_padding() -> None:
    token = encrypt_text("url-safe?", SECRET)
    assert "=" not in token
    assert "+" not in token and "/" not in token
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert set(token) <= allowed


def test_wrong_secret_raises_decryption_error() -> None:
    token = encrypt_text("top secret", SECRET)
    with pytest.raises(DecryptionError):
        decrypt_text(token, "another-secret")


def test_tampered_ciphertext_raises_decryption_error() -> None:
    token = encrypt_text("top secret", SECRET)
    middle = len(token) // 2
    replacement = "A" if token[middle] != "A" else "B"
    tampered = token[:middle] + replacement + token[middle + 1 :]
    with pytest.raises(DecryptionError):
        decrypt_text(tampered, SECRET)


@pytest.mark.parametrize("bad_token", ["", "not-base64***", "AAAA", "dG9vLXNob3J0"])
def test_malformed_token_raises_decryption_error(bad_token: str) -> None:
    with pytest.raises(DecryptionError):
        decrypt_text(bad_token, SECRET)


def test_empty_secret_is_rejected() -> None:
    with pytest.raises(ValueError):
        encrypt_text("data", "")


def test_bytes_roundtrip() -> None:
    raw = bytes(range(256))
    token = encrypt_bytes(raw, SECRET)
    assert decrypt_bytes(token, SECRET) == raw
    # bytes 密钥与同内容 str 密钥等价
    assert decrypt_bytes(token, SECRET.encode()) == raw


def test_generate_secret_key() -> None:
    first = generate_secret_key()
    second = generate_secret_key()
    assert first != second
    assert len(first) >= 32
    assert encrypt_text("x", first) != encrypt_text("x", second)
    with pytest.raises(ValueError):
        generate_secret_key(0)


def test_app_level_crypto_uses_configured_secret_key() -> None:
    settings = Settings(security=SecuritySettings(crypto=CryptoSettings(secret_key="app-key")))
    token = app_encrypt_text("配置密钥加密", settings=settings)

    assert app_decrypt_text(token, settings=settings) == "配置密钥加密"
    with pytest.raises(DecryptionError):
        app_decrypt_text(token, settings=Settings(security=SecuritySettings()))


def test_dump_settings_masks_security_secrets() -> None:
    settings = Settings(
        security=SecuritySettings(
            jwt={"secret_key": "jwt-secret-value"},  # type: ignore[arg-type]
            crypto=CryptoSettings(secret_key="crypto-secret-value"),
        )
    )

    data = dump_settings(settings)

    assert data["security"]["jwt"]["secret_key"] == "***"
    assert data["security"]["crypto"]["secret_key"] == "***"
    assert "jwt-secret-value" not in str(data)
    assert "crypto-secret-value" not in str(data)

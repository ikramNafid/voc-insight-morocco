
import pytest
from cryptography.fernet import Fernet

from app.core import credential_security as security


@pytest.fixture
def encryption_key(monkeypatch):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr(
        security.settings,
        "CREDENTIALS_ENCRYPTION_KEY",
        key
    )
    return key


# =========================
# _get_fernet
# =========================

def test_get_fernet_success(encryption_key):
    fernet = security._get_fernet()
    assert isinstance(fernet, Fernet)


def test_get_fernet_missing_key(monkeypatch):
    monkeypatch.setattr(
        security.settings,
        "CREDENTIALS_ENCRYPTION_KEY",
        "   "
    )

    with pytest.raises(RuntimeError, match="not configured"):
        security._get_fernet()


def test_get_fernet_invalid_key(monkeypatch):
    monkeypatch.setattr(
        security.settings,
        "CREDENTIALS_ENCRYPTION_KEY",
        "invalid-key"
    )

    with pytest.raises(RuntimeError, match="invalid"):
        security._get_fernet()


# =========================
# encrypt_secret
# =========================

def test_encrypt_secret_success(encryption_key):
    secret = "my-super-secret-token"

    encrypted = security.encrypt_secret(secret)

    assert encrypted != secret
    assert isinstance(encrypted, str)


@pytest.mark.parametrize("secret", ["", "   ", "\t"])
def test_encrypt_secret_empty(secret, encryption_key):
    with pytest.raises(ValueError, match="cannot be empty"):
        security.encrypt_secret(secret)


# =========================
# decrypt_secret
# =========================

def test_decrypt_secret_success(encryption_key):
    secret = "my-super-secret-token"

    encrypted = security.encrypt_secret(secret)
    decrypted = security.decrypt_secret(encrypted)

    assert decrypted == secret


def test_decrypt_secret_invalid_token(encryption_key):
    with pytest.raises(RuntimeError, match="cannot be decrypted"):
        security.decrypt_secret("invalid-encrypted-token")


def test_decrypt_secret_wrong_key(monkeypatch):
    key1 = Fernet.generate_key().decode()
    key2 = Fernet.generate_key().decode()

    monkeypatch.setattr(
        security.settings,
        "CREDENTIALS_ENCRYPTION_KEY",
        key1
    )

    encrypted = security.encrypt_secret("my-secret")

    monkeypatch.setattr(
        security.settings,
        "CREDENTIALS_ENCRYPTION_KEY",
        key2
    )

    with pytest.raises(RuntimeError, match="cannot be decrypted"):
        security.decrypt_secret(encrypted)


# =========================
# mask_secret
# =========================

@pytest.mark.parametrize(
    "secret",
    [
        "12345678",
        "1234",
        "a",
        ""
    ]
)
def test_mask_secret_short(secret):
    assert security.mask_secret(secret) == "********"


def test_mask_secret_long():
    secret = "abcdefghijklmnop"

    masked = security.mask_secret(secret)

    assert masked == "abcd...mnop"
    assert secret not in masked

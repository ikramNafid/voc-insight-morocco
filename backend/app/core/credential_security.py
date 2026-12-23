
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _get_fernet() -> Fernet:
    key = settings.CREDENTIALS_ENCRYPTION_KEY.strip()

    if not key:
        raise RuntimeError(
            "CREDENTIALS_ENCRYPTION_KEY is not configured."
        )

    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "CREDENTIALS_ENCRYPTION_KEY is invalid."
        ) from exc


def encrypt_secret(secret: str) -> str:
    if not secret or not secret.strip():
        raise ValueError("Secret cannot be empty.")

    return _get_fernet().encrypt(
        secret.encode("utf-8")
    ).decode("utf-8")


def decrypt_secret(encrypted_secret: str) -> str:
    try:
        return _get_fernet().decrypt(
            encrypted_secret.encode("utf-8")
        ).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError(
            "Credential cannot be decrypted. Check the encryption key."
        ) from exc


def mask_secret(secret: str) -> str:
    if len(secret) <= 8:
        return "********"

    return f"{secret[:4]}...{secret[-4:]}"

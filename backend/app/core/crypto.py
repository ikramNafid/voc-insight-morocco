"""Chiffrement symétrique des jetons OAuth stockés en base.

Les jetons d'accès et de rafraîchissement ne sont jamais renvoyés par l'API ni écrits
en clair dans les fichiers de configuration. La clé est dérivée de TOKEN_ENCRYPTION_KEY
(ou, à défaut, de SECRET_KEY) : changer cette valeur rend les jetons illisibles et
impose une reconnexion du connecteur.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


class TokenCryptoError(Exception):
    """Le jeton stocké ne peut pas être déchiffré (clé changée ou donnée corrompue)."""


def _fernet() -> Fernet:
    secret = settings.TOKEN_ENCRYPTION_KEY or settings.SECRET_KEY
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise TokenCryptoError("Jeton OAuth illisible : reconnexion du connecteur nécessaire.") from exc

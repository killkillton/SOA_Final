import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings


def _aes_key() -> bytes:
    return hashlib.sha256(settings.pii_encryption_key.encode("utf-8")).digest()


def encrypt_document_number(raw: str) -> str:
    nonce = os.urandom(12)
    ciphertext = AESGCM(_aes_key()).encrypt(nonce, raw.strip().encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_document_number(token: str) -> str:
    blob = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ciphertext = blob[:12], blob[12:]
    return AESGCM(_aes_key()).decrypt(nonce, ciphertext, None).decode("utf-8")


def mask_document_number(raw: str) -> str:
    s = raw.strip()
    if len(s) <= 4:
        return "*" * len(s)
    return "*" * (len(s) - 4) + s[-4:]

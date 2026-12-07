import base64
import hashlib
import hmac
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings


def _aes_key() -> bytes:
    return hashlib.sha256(settings.pii_encryption_key.encode("utf-8")).digest()


def _hmac_index_key() -> bytes:
    # Context-separated subkey for deterministic blind indexing (supports key rotation isolation).
    return hmac.new(_aes_key(), b"stayvn:guest-profile-doc-index:v1", hashlib.sha256).digest()


def normalize_document_number(raw: str) -> str:
    return re.sub(r"\s+", "", str(raw or "").strip()).upper()


def normalize_email(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower()
    return cleaned or None


def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D+", "", raw.strip())
    return digits or None


def hash_document_number(doc_type: str, raw: str) -> str:
    norm_type = str(doc_type or "").strip().upper()
    norm_num = normalize_document_number(raw)
    payload = f"{norm_type}:{norm_num}".encode("utf-8")
    return hmac.new(_hmac_index_key(), payload, hashlib.sha256).hexdigest()


def encrypt_document_number(raw: str) -> str:
    nonce = os.urandom(12)
    normalized = normalize_document_number(raw)
    ciphertext = AESGCM(_aes_key()).encrypt(nonce, normalized.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_document_number(token: str) -> str:
    blob = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ciphertext = blob[:12], blob[12:]
    return AESGCM(_aes_key()).decrypt(nonce, ciphertext, None).decode("utf-8")


def mask_document_number(raw: str) -> str:
    s = normalize_document_number(raw)
    if len(s) <= 4:
        return "*" * len(s)
    return "*" * (len(s) - 4) + s[-4:]

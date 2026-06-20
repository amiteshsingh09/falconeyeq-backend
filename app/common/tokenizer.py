import base64
import hashlib

from cryptography.fernet import Fernet

from app.config import settings


def _get_fernet() -> Fernet:
    key = settings.TOKENIZER_KEY.encode()
    # Derive a 32-byte key and base64-url-encode it for Fernet
    derived = base64.urlsafe_b64encode(hashlib.sha256(key).digest())
    return Fernet(derived)


def tokenize(value: str) -> str:
    """Encrypt PII (Emirates ID, IBAN) to a deterministic token."""
    if not value:
        return value
    return _get_fernet().encrypt(value.encode()).decode()


def detokenize(token: str) -> str:
    """Decrypt a token back to the original PII value."""
    if not token:
        return token
    return _get_fernet().decrypt(token.encode()).decode()


def tokenize_card(card_number: str) -> str:
    """Mask card keeping first 6 and last 4 digits."""
    if not card_number or len(card_number) < 10:
        return card_number
    clean = card_number.replace(" ", "").replace("-", "")
    return clean[:6] + "X" * (len(clean) - 10) + clean[-4:]

"""Target database URLs are stored encrypted (Fernet), because they hold a password."""

from cryptography.fernet import Fernet


def encrypt_url(url: str, key: str) -> str:
    return Fernet(key).encrypt(url.encode()).decode()


def decrypt_url(token: str, key: str) -> str:
    return Fernet(key).decrypt(token.encode()).decode()

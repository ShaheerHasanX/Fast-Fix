from secrets import token_urlsafe
import re

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


_passwords = PasswordHasher()
_dummy_hash = _passwords.hash(token_urlsafe(32))
_email_pattern = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def valid_email(value):
    return len(value) <= 254 and bool(_email_pattern.fullmatch(value))


def hash_password(value):
    return _passwords.hash(value)


def verify_password(stored_hash, password):
    if not password or len(password) > 128:
        return False
    try:
        matched = _passwords.verify(stored_hash or _dummy_hash, password)
        return bool(stored_hash and matched)
    except (VerificationError, InvalidHashError):
        return False

import hashlib


def hash_password(pw):
    """Hash a plaintext password."""
    return hashlib.sha256(pw.encode()).hexdigest()


def verify_password(pw, expected):
    return hash_password(pw) == expected

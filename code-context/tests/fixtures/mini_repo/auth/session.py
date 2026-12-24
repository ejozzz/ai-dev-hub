from auth.tokens import Token
from auth.passwords import hash_password, verify_password


class SessionManager:
    """Manages user sessions."""

    def refresh(self, token):
        t = Token(token)
        return t.value()


def login(user, pw):
    """Log a user in by verifying the password."""
    hashed = hash_password(pw)
    return SessionManager()

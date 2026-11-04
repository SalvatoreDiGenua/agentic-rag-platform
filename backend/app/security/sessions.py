"""Signed, expiring cookie sessions for the initial single-operator deployment.

There is deliberately no anonymous user-id login: this module requires an
operator-configured PBKDF2 password hash and a distinct session signing key.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from getpass import getpass

COOKIE_NAME = "rag_session"
SESSION_LIFETIME_SECONDS = 8 * 60 * 60
HASH_ITERATIONS = 310_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, HASH_ITERATIONS)
    return f"pbkdf2_sha256${HASH_ITERATIONS}${salt.hex()}${digest.hex()}"


def check_password(password: str, encoded_hash: str) -> bool:
    try:
        algorithm, iterations_str, salt_hex, expected_hex = encoded_hash.split("$")
        iterations = int(iterations_str)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= iterations <= 1_000_000:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
        if len(salt) < 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def create_session(username: str, secret: str, now: int | None = None) -> str:
    if len(secret) < 32:
        raise ValueError("AUTH_SESSION_SECRET must contain at least 32 characters")
    payload = {"sub": username, "exp": (now if now is not None else int(time.time())) + SESSION_LIFETIME_SECONDS}
    encoded = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = _b64(hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest())
    return f"{encoded}.{signature}"


def verify_session(token: str | None, secret: str, username: str, now: int | None = None) -> bool:
    if not token or len(secret) < 32:
        return False
    try:
        encoded, signature = token.split(".")
        expected = _b64(hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return False
        data = json.loads(_unb64(encoded))
        return (
            isinstance(data, dict)
            and data.get("sub") == username
            and type(data.get("exp")) is int
            and data["exp"] > (now if now is not None else int(time.time()))
        )
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return False


if __name__ == "__main__":
    print(hash_password(getpass("Operator password: ")))

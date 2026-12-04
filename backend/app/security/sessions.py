"""Signed, expiring cookie sessions for the initial single-operator deployment.

There is deliberately no anonymous user-id login: this module requires an
operator-configured PBKDF2 password hash and a distinct session signing key.
"""

import hashlib
import hmac
import json
import secrets
import time
from getpass import getpass

from itsdangerous import BadData, Signer
from itsdangerous.encoding import base64_decode, base64_encode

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
        # Il confronto a tempo costante evita di rivelare prefissi del digest tramite la
        # durata della verifica.
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _session_signer(secret: str) -> Signer:
    return Signer(secret, key_derivation="none", digest_method=hashlib.sha256)


def create_session(username: str, secret: str, now: int | None = None) -> str:
    if len(secret) < 32:
        raise ValueError("AUTH_SESSION_SECRET must contain at least 32 characters")
    payload = {
        "sub": username,
        "exp": (now if now is not None else int(time.time()))
        + SESSION_LIFETIME_SECONDS,
    }
    encoded = base64_encode(json.dumps(payload, separators=(",", ":")).encode())
    return _session_signer(secret).sign(encoded).decode()


def verify_session(
    token: str | None, secret: str, username: str, now: int | None = None
) -> bool:
    if not token or len(secret) < 32:
        return False
    try:
        if token.count(".") != 1:
            return False
        signer = _session_signer(secret)
        encoded = signer.unsign(token)
        if signer.sign(encoded).decode() != token:
            return False
        # Si leggono identità e scadenza soltanto dopo aver verificato la firma del
        # cookie.
        data = json.loads(base64_decode(encoded.decode("ascii")))
        return (
            isinstance(data, dict)
            and data.get("sub") == username
            and type(data.get("exp")) is int
            and data["exp"] > (now if now is not None else int(time.time()))
        )
    except (BadData, ValueError, TypeError):
        return False


if __name__ == "__main__":
    print(hash_password(getpass("Operator password: ")))

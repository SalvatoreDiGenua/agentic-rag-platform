# I cookie firmati con il formato storico sono fixture di compatibilità. I casi anomali
# controllano firme e scadenze prima di accettare una sessione.

import base64
import hashlib
import hmac
import json

import pytest

from app.security.sessions import create_session, verify_session

SECRET = "compatibility-test-secret-with-at-least-32-characters"


def legacy_cookie(payload):
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=")
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET.encode(), encoded, hashlib.sha256).digest()
    ).rstrip(b"=")
    return (encoded + b"." + signature).decode()


@pytest.mark.parametrize("name", ["operator", "Salvatore è qui", "x" * 500])
def test_cookie_protocol_is_identical_and_preserves_existing_sessions(name):
    token = legacy_cookie({"sub": name, "exp": 28900})
    assert create_session(name, SECRET, now=100) == token
    assert verify_session(token, SECRET, name, now=28899)
    assert not verify_session(token, SECRET, name, now=28900)
    assert not verify_session(token, SECRET, "other", now=101)
    assert not verify_session(token, SECRET + "wrong", name, now=101)


@pytest.mark.parametrize("exp", [True, "28900", None, 28900.0])
def test_signed_noninteger_expiry_is_rejected(exp):
    assert not verify_session(
        legacy_cookie({"sub": "operator", "exp": exp}), SECRET, "operator", now=100
    )


@pytest.mark.parametrize("suffix", ["=", "bad", ".extra", "\n"])
def test_modified_signature_is_rejected_even_when_decodable(suffix):
    token = legacy_cookie({"sub": "operator", "exp": 28900})
    assert not verify_session(token + suffix, SECRET, "operator", now=101)


@pytest.mark.parametrize("token", [None, "", "a", "a.b", "☃.abc", b"a.b"])
def test_malformed_cookie_is_rejected(token):
    assert not verify_session(token, SECRET, "operator", now=101)


def test_bad_secret_rejected_before_signing():
    with pytest.raises(ValueError):
        create_session("operator", "short", now=100)


def test_application_signer_uses_library_verification(monkeypatch):
    from itsdangerous import BadSignature, Signer

    token = legacy_cookie({"sub": "operator", "exp": 28900})

    def reject(self, value):
        raise BadSignature("revoked by signing policy")

    monkeypatch.setattr(Signer, "unsign", reject)
    assert not verify_session(token, SECRET, "operator", now=101)


@pytest.mark.parametrize("invalid_segment", [b"a", b"extra-dot", b"unicode"])
def test_signed_malformed_payload_cannot_authenticate(invalid_segment):
    segment = invalid_segment
    if segment == b"unicode":
        segment = (
            legacy_cookie({"sub": "operator", "exp": 28900}).split(".")[0].encode()
            + "☃".encode()
        )
    if segment == b"extra-dot":
        segment = (
            legacy_cookie({"sub": "operator", "exp": 28900}).split(".")[0].encode()
            + b"."
        )
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET.encode(), segment, hashlib.sha256).digest()
    ).rstrip(b"=")
    token = (segment + b"." + signature).decode()
    assert not verify_session(token, SECRET, "operator", now=101)

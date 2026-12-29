import time
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from askora.auth.firebase import FirebaseVerifier, InvalidToken

PROJECT = "demo-project"


def _certificate():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return key, certificate.public_bytes(serialization.Encoding.PEM).decode()


KEY, PEM = _certificate()
OTHER_KEY, _ = _certificate()


def token(key=KEY, kid="k1", algorithm="RS256", drop=(), **claims):
    now = int(time.time())
    body = {
        "iss": f"https://securetoken.google.com/{PROJECT}",
        "aud": PROJECT,
        "sub": "uid-1",
        "iat": now - 10,
        "auth_time": now - 10,
        "exp": now + 3600,
        "email": "person@example.com",
        "name": "Person",
        "picture": "https://example.com/a.png",
        "firebase": {"sign_in_provider": "google.com"},
        **claims,
    }
    for name in drop:
        del body[name]
    return jwt.encode(body, key, algorithm=algorithm, headers={"kid": kid})


@pytest.fixture
async def verifier():
    calls = []

    def certificates(request):
        calls.append(request)
        return httpx.Response(200, json={"k1": PEM}, headers={"Cache-Control": "public, max-age=600"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(certificates)) as http:
        instance = FirebaseVerifier(PROJECT, http)
        instance.calls = calls
        yield instance


async def test_valid_token_and_cached_certificates(verifier):
    identity = await verifier.verify(token())
    assert (identity.uid, identity.email, identity.name) == ("uid-1", "person@example.com", "Person")
    await verifier.verify(token())
    assert len(verifier.calls) == 1


async def test_clock_skew_is_tolerated_for_60_seconds(verifier):
    now = int(time.time())
    await verifier.verify(token(iat=now + 45, auth_time=now + 45))
    await verifier.verify(token(exp=now - 45))


@pytest.mark.parametrize(
    "make",
    [
        lambda: "not-a-token",
        lambda: token(key=OTHER_KEY),
        lambda: token(kid="unknown"),
        lambda: token(key="shared-secret-shared-secret-shared", algorithm="HS256"),
        lambda: token(aud="another-project"),
        lambda: token(iss="https://securetoken.google.com/another"),
        lambda: token(exp=int(time.time()) - 120),
        lambda: token(iat=int(time.time()) + 120),
        lambda: token(auth_time=int(time.time()) + 120),
        lambda: token(auth_time=0),
        lambda: token(drop=["auth_time"]),
        lambda: token(drop=["exp"]),
        lambda: token(drop=["iat"]),
        lambda: token(sub=""),
        lambda: token(sub="é" * 65),
    ],
)
async def test_rejected_tokens(verifier, make):
    with pytest.raises(InvalidToken):
        await verifier.verify(make())

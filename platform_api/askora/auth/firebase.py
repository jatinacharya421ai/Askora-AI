"""Firebase ID token verification against Google's secure-token certificates.

This is the certificate-only path: it needs the project ID and no service
account. The accepted algorithm, issuer, audience and claims are all explicit.
"""

import asyncio
import re
import time
from dataclasses import dataclass

import httpx
import jwt
from cryptography.x509 import load_pem_x509_certificate

CERTIFICATES_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
LEEWAY_SECONDS = 60  # the most Firebase's own libraries allow, for computers with a slow clock
DEFAULT_CACHE_SECONDS = 3600
MAX_UID_BYTES = 128


class InvalidToken(Exception):
    """The credential itself is unacceptable (not an outage)."""


@dataclass(frozen=True)
class Identity:
    uid: str
    email: str = ""
    name: str = ""
    avatar: str = ""
    provider: str = "google.com"


class FirebaseVerifier:
    def __init__(self, project_id: str, http: httpx.AsyncClient):
        self._project_id = project_id
        self._http = http
        self._keys: dict[str, object] = {}
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> Identity:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidToken("malformed token") from exc
        if header.get("alg") != "RS256":
            raise InvalidToken("unexpected algorithm")
        key = (await self._certificates()).get(header.get("kid", ""))
        if key is None:
            raise InvalidToken("unknown signing key")
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self._project_id,
                issuer=f"https://securetoken.google.com/{self._project_id}",
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "aud", "iss", "sub"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken(type(exc).__name__) from exc
        return identity_from_claims(claims, time.time())

    async def _certificates(self) -> dict[str, object]:
        async with self._lock:
            if time.monotonic() >= self._expires:
                response = await self._http.get(CERTIFICATES_URL, timeout=10)
                response.raise_for_status()
                self._keys = {
                    kid: load_pem_x509_certificate(pem.encode()).public_key()
                    for kid, pem in response.json().items()
                }
                match = re.search(r"max-age=(\d+)", response.headers.get("cache-control", ""))
                self._expires = time.monotonic() + (int(match[1]) if match else DEFAULT_CACHE_SECONDS)
            return self._keys


def identity_from_claims(claims: dict, now: float) -> Identity:
    uid = claims.get("sub")
    if not isinstance(uid, str) or not uid or len(uid.encode()) > MAX_UID_BYTES:
        raise InvalidToken("invalid subject")
    auth_time = claims.get("auth_time")
    if isinstance(auth_time, bool) or not isinstance(auth_time, int | float) or auth_time <= 0:
        raise InvalidToken("missing authentication time")
    if auth_time > now + LEEWAY_SECONDS:
        raise InvalidToken("authentication time is in the future")

    def text(name: str) -> str:
        value = claims.get(name)
        return value.replace("\x00", "") if isinstance(value, str) else ""

    firebase = claims.get("firebase")
    provider = firebase.get("sign_in_provider") if isinstance(firebase, dict) else None
    return Identity(
        uid=uid,
        email=text("email"),
        name=text("name"),
        avatar=text("picture"),
        provider=provider if isinstance(provider, str) and provider else "google.com",
    )

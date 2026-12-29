import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from askora.auth.credits import effective_plan, plan_expiry
from askora.billing.catalog import PLANS, is_test_mode
from askora.billing.razorpay import valid_signature
from askora.chat.schemas import Artifact, ArtifactFile, Attachment, MessageIn
from askora.chat.service import automatic_title, new_title, recent_limit, renamed_title, validate_batch
from askora.shared.database import new_id
from askora.shared.errors import ApiError
from askora.shared.settings import AuthSettings, GatewaySettings, parse_duration

NOW = datetime(2026, 12, 29, tzinfo=UTC)
USER = "a" * 24


@pytest.mark.parametrize(
    ("text", "expected"),
    [("168h", timedelta(days=7)), ("1h30m", timedelta(minutes=90)), ("1.5s", timedelta(seconds=1.5))],
)
def test_go_durations(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "7d", "10", "5m extra"])
def test_bad_durations(text):
    with pytest.raises(ValueError):
        parse_duration(text)


def test_missing_settings_name_only_this_service(monkeypatch):
    for name in ("INTERNAL_TOKEN", "DATABASE_URL", "AUTH_DATABASE_URL", "FIREBASE_PROJECT_ID"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValidationError) as error:
        AuthSettings(_env_file=None)
    message = str(error.value)
    assert "internal_token" in message and "firebase_project_id" in message
    assert "razorpay" not in message


def test_service_specific_database_url_wins(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://shared/db")
    monkeypatch.setenv("AUTH_DATABASE_URL", "postgresql+psycopg://auth/db")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "p")
    monkeypatch.setenv("INTERNAL_TOKEN", "t")
    assert AuthSettings(_env_file=None).database_url == "postgresql+psycopg://auth/db"


def test_gateway_defaults(monkeypatch):
    for name in ("COOKIE_SECURE", "TRUST_PROXY", "SESSION_TTL"):
        monkeypatch.delenv(name, raising=False)
    url = "http://x:1/"
    settings = GatewaySettings(
        _env_file=None, internal_token="t", redis_url="redis://x", auth_service_url=url,
        chat_service_url=url, billing_service_url=url, agent_service_url=url,
    )  # fmt: skip
    assert settings.cookie_secure and not settings.trust_proxy
    assert settings.session_ttl == timedelta(hours=168)
    assert settings.auth_service_url == "http://x:1"
    limits = (settings.rate_limit_login_per_min, settings.rate_limit_api_per_min)
    assert (*limits, settings.rate_limit_agent_per_min) == (10, 120, 20)


def test_plan_is_kept_at_the_exact_expiry():
    assert effective_plan("pro", NOW, NOW) == "pro"
    assert effective_plan("pro", NOW - timedelta(microseconds=1), NOW) == "free"
    assert effective_plan("free", None, NOW) == "free"
    assert plan_expiry(NOW, 30) == NOW + timedelta(days=30)


def test_ids_are_24_hex():
    ids = {new_id() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(len(i) == 24 and set(i) <= set("0123456789abcdef") for i in ids)


def test_titles():
    assert new_title("  \n ") == "New Chat"
    assert new_title("  a \t b ") == "a b"
    assert new_title("é" * 100) == "é" * 100
    for call in (lambda: new_title("é" * 101), lambda: renamed_title("  "), lambda: renamed_title("x" * 101)):
        with pytest.raises(ApiError) as error:
            call()
        assert error.value.status == 400


def test_automatic_title_boundaries():
    def title(text):
        return automatic_title([MessageIn(role="user", content=text)])

    assert title("ñ" * 60) == "ñ" * 60
    assert title("ñ" * 61) == "ñ" * 60 + "…"
    assert title("a" * 59 + " bcd") == "a" * 59 + "…"
    assert title("   ") is None
    pair = [MessageIn(role="assistant", content="hi"), MessageIn(role="user", content="question")]
    assert automatic_title(pair) == "question"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, 20), ("", 20), ("abc", 20), ("0", 20), ("-1", 20), ("101", 20), ("1", 1), ("100", 100),
     ("9" * 5000, 20)],
)  # fmt: skip
def test_recent_limit(raw, expected):
    assert recent_limit(raw) == expected


def _message(**kwargs):
    return MessageIn(**{"role": "user", "content": "x", **kwargs})


def _files(count, content=""):
    return [Artifact(files=[ArtifactFile(name="a", content=content)] * count)]


def test_batch_limits():
    owned = Attachment(file_id=f"{USER}/c/f")
    for good in (
        [_message()] * 10,
        [_message(content="é" * 100_000)],
        [_message(artifacts=_files(30))],
        [_message(attachments=[owned])],
    ):
        validate_batch(USER, good)
    for bad in (
        [],
        [_message()] * 11,
        [_message(role="system")],
        [_message(content="é" * 100_000 + "a")],
        [_message(artifacts=_files(31))],
        [_message(artifacts=_files(1, "a" * 200_001))],
        [_message(attachments=[Attachment(file_id=f"{'b' * 24}/c/f")])],
        [_message(attachments=[Attachment(file_id=f"{USER}x/c/f")])],
    ):
        with pytest.raises(ApiError):
            validate_batch(USER, bad)


def test_catalog_and_signature():
    assert [(p.id, p.paise, p.credits, p.validity_days) for p in PLANS] == [
        ("starter", 19_900, 500, 30),
        ("pro", 49_900, 1000, 30),
    ]
    assert is_test_mode("rzp_test_x") and not is_test_mode("rzp_test_") and not is_test_mode("rzp_live_x")
    digest = hmac.new(b"secret", b"order|pay", hashlib.sha256).hexdigest()
    assert valid_signature("secret", b"order|pay", digest)
    assert not valid_signature("secret", b"order|pay", digest.upper())
    assert not valid_signature("secret", b"order|pay", "é")

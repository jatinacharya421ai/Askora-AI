"""Environment settings. Each service declares only what it needs, so a missing
secret stops the service that uses it and no other."""

import re
from datetime import timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, AliasChoices, BeforeValidator, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_DURATION = re.compile(r"(\d+(?:\.\d+)?)(ns|us|µs|ms|s|m|h)")
_UNIT_SECONDS = {"ns": 1e-9, "us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1, "m": 60, "h": 3600}


def parse_duration(value: object) -> object:
    """Accept Go-style durations such as 168h or 1h30m."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    parts = _DURATION.findall(text)
    if not parts or "".join(n + u for n, u in parts) != text:
        raise ValueError(f"invalid duration {value!r}, expected something like 168h or 30m")
    return timedelta(seconds=sum(float(n) * _UNIT_SECONDS[u] for n, u in parts))


def _http_url(value: str) -> str:
    if not re.match(r"^https?://[^/\s]+", value):
        raise ValueError("expected an http:// or https:// URL")
    return value.rstrip("/")


def _database_url(value: str) -> str:
    if not value.startswith("postgresql+psycopg://"):
        raise ValueError("expected a postgresql+psycopg:// URL")
    return value


GoDuration = Annotated[timedelta, BeforeValidator(parse_duration)]
ServiceUrl = Annotated[str, AfterValidator(_http_url)]
DatabaseUrl = Annotated[str, AfterValidator(_database_url)]


def database_url_field(service: str):
    """A process reads DATABASE_URL; a shared .env can hold one URL per service."""
    name = f"{service.upper()}_DATABASE_URL"
    return Field(validation_alias=AliasChoices(name, "DATABASE_URL", "database_url"))


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )

    log_level: str = "INFO"
    internal_token: str = Field(min_length=1)
    service_auth: Literal["off", "google"] = "off"


class AuthSettings(ServiceSettings):
    database_url: DatabaseUrl = database_url_field("auth")
    firebase_project_id: str = Field(min_length=1)
    starting_credits: int = Field(default=50, ge=0)


class ChatSettings(ServiceSettings):
    database_url: DatabaseUrl = database_url_field("chat")
    agent_service_url: ServiceUrl | None = None


class BillingSettings(ServiceSettings):
    database_url: DatabaseUrl = database_url_field("billing")
    auth_service_url: ServiceUrl
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    @property
    def payments_enabled(self) -> bool:
        """Off until both keys are set. Live keys also need the webhook, because without it
        a customer who pays and closes the page would never get the credits."""
        if not (self.razorpay_key_id and self.razorpay_key_secret):
            return False
        return self.razorpay_key_id.startswith("rzp_test_") or bool(self.razorpay_webhook_secret)


class GatewaySettings(ServiceSettings):
    redis_url: str = Field(min_length=1)
    auth_service_url: ServiceUrl
    chat_service_url: ServiceUrl
    billing_service_url: ServiceUrl
    agent_service_url: ServiceUrl
    cookie_secure: bool = True
    trust_proxy: bool = False
    session_ttl: GoDuration = timedelta(hours=168)
    rate_limit_login_per_min: int = Field(default=10, ge=1)
    rate_limit_api_per_min: int = Field(default=120, ge=1)
    rate_limit_agent_per_min: int = Field(default=20, ge=1)
    static_dir: str = ""

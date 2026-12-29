"""Application factory, correlation IDs, request logs, body limits and wire models."""

import json
import logging
import sys
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Annotated, Any

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, PlainSerializer, ValidationError, model_validator
from pydantic.alias_generators import to_camel

from .errors import bad_request, error_response, install_error_handlers, internal, too_large

REQUEST_ID_HEADER = "x-request-id"
request_id_var: ContextVar[str] = ContextVar("request_id", default="")
access_log = logging.getLogger("askora.access")
log = logging.getLogger("askora.http")


# --- logging -----------------------------------------------------------------


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "severity": record.levelname,
            "service": self.service,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(service: str, level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger("askora")
    root.handlers = [handler]
    root.propagate = False
    root.setLevel(level.upper())
    # These log full URLs, which can contain private object keys.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


# --- middleware --------------------------------------------------------------


class RequestContextMiddleware:
    """Assigns the request ID, writes the access log and converts crashes to JSON.

    Pure ASGI on purpose: BaseHTTPMiddleware would sit between a streamed body
    and the client's disconnect signal.
    """

    def __init__(self, app, trust_request_id: bool):
        self.app = app
        self.trust_request_id = trust_request_id

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER.encode(), b"").decode("latin-1")
        usable = self.trust_request_id and 0 < len(incoming) <= 128 and incoming.isprintable()
        request_id = incoming if usable else uuid.uuid4().hex
        reset = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 0
        sent_bytes = 0

        async def send_wrapped(message):
            nonlocal status, sent_bytes
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [h for h in message.get("headers", []) if h[0].lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            elif message["type"] == "http.response.body":
                sent_bytes += len(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapped)
        except Exception:
            log.exception("unhandled error")
            if status:
                raise
            await error_response(internal())(scope, receive, send_wrapped)
        finally:
            if scope["path"] != "/healthz":
                access_log.info(
                    "request",
                    extra={
                        "fields": {
                            "method": scope["method"],
                            "path": scope["path"],
                            "status": status,
                            "bytes": sent_bytes,
                            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                        }
                    },
                )
            request_id_var.reset(reset)


def create_service_app(service: str, lifespan, *, trust_request_id: bool = True) -> FastAPI:
    app = FastAPI(
        title=f"Askora AI {service}",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )
    install_error_handlers(app)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    app.state.service = service
    app.state.trust_request_id = trust_request_id
    return app


def finish_app(app: FastAPI) -> FastAPI:
    """Add the outermost middleware last so it also covers every inner layer."""
    app.add_middleware(RequestContextMiddleware, trust_request_id=app.state.trust_request_id)
    return app


# --- bodies ------------------------------------------------------------------


def declared_length(request: Request) -> int:
    value = request.headers.get("content-length", "")
    return int(value) if value.isascii() and value.isdigit() else 0


async def limited_stream(request: Request, limit: int) -> AsyncIterator[bytes]:
    """Yield the body, enforcing the cap on actual bytes and not only the header."""
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise too_large()
        if chunk:
            yield chunk


async def read_body(request: Request, limit: int) -> bytes:
    if declared_length(request) > limit:
        raise too_large()
    return b"".join([chunk async for chunk in limited_stream(request, limit)])


class WireModel(BaseModel):
    """camelCase JSON, unknown fields rejected, null treated as an omitted field."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _null_is_omitted(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if value is not None}
        return data

    def wire(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


def _format_time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


WireTime = Annotated[datetime, PlainSerializer(_format_time, return_type=str, when_used="json")]


def json_body[M: BaseModel](model: type[M], limit: int, *, allow_empty: bool = False) -> Callable:
    """Dependency that reads one bounded JSON object and reports problems as 400."""

    async def dependency(request: Request) -> M:
        raw = await read_body(request, limit)
        if not raw.strip():
            if allow_empty:
                return model()
            raise bad_request("A JSON body is required.")
        try:
            return model.model_validate_json(raw)
        except ValidationError:
            raise bad_request() from None

    return dependency


# --- streaming ---------------------------------------------------------------


class ManagedStreamingResponse(StreamingResponse):
    """Always runs `on_close`, including when the client leaves mid-send."""

    def __init__(self, *args, on_close: Callable, **kwargs):
        super().__init__(*args, **kwargs)
        self._on_close = on_close

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self._on_close()

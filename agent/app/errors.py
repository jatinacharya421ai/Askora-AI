"""Errors that are safe to show. Anything else becomes a generic message."""

from typing import Any

BUSY_STATUSES = frozenset({429, 503, 529})


class AgentError(Exception):
    def __init__(self, status: int, code: str, title: str, message: str):
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code
        self.title = title
        self.message = message

    def body(self) -> dict[str, Any]:
        return {"status": self.status, "code": self.code, "title": self.title, "message": self.message}


def bad_request(message: str, title: str = "Check your message") -> AgentError:
    return AgentError(400, "bad_request", title, message)


def not_found(message: str = "Conversation not found.") -> AgentError:
    return AgentError(404, "not_found", "Not found", message)


def not_configured(feature: str) -> AgentError:
    return AgentError(503, "not_configured", "Not available yet", f"{feature} is not set up on this server.")


def busy() -> AgentError:
    message = "Too many people are asking at once. Wait a minute and try again."
    return AgentError(503, "ai_busy", "The AI is busy", message)


def is_busy(exc: BaseException | None) -> bool:
    """Whether a provider refused because of a rate limit or overload. Each client library
    has its own error types, so look for the HTTP status along the chain of causes."""
    for _ in range(10):
        if exc is None:
            return False
        response = getattr(exc, "response", None)
        statuses = (
            getattr(exc, "code", None),
            getattr(exc, "status_code", None),
            getattr(response, "status_code", None),
        )
        if any(status in BUSY_STATUSES for status in statuses if isinstance(status, int)):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def internal() -> AgentError:
    return AgentError(500, "internal", "Something went wrong", "Please try again in a moment.")

"""Title and batch rules, independent of HTTP and SQL."""

import re

from askora.shared.errors import bad_request, not_found

from .schemas import MessageIn

DEFAULT_TITLE = "New Chat"
MAX_TITLE = 100
AUTO_TITLE = 60
MAX_BATCH = 10
MAX_FILES = 30
MAX_CONTENT_BYTES = 200_000
ROLES = frozenset({"user", "assistant"})
DEFAULT_RECENT = 20
MAX_RECENT = 100
_ID = re.compile(r"[0-9a-f]{24}")


def collapse(text: str) -> str:
    return " ".join(text.replace("\x00", "").split())


def require_id(value: str) -> str:
    """A malformed ID looks exactly like a missing or foreign thread."""
    if not _ID.fullmatch(value):
        raise thread_not_found()
    return value


def thread_not_found():
    return not_found("Conversation not found.")


def new_title(raw: str) -> str:
    return _checked(collapse(raw) or DEFAULT_TITLE)


def renamed_title(raw: str) -> str:
    title = collapse(raw)
    if not title:
        raise bad_request("A title is required.")
    return _checked(title)


def _checked(title: str) -> str:
    if len(title) > MAX_TITLE:
        raise bad_request(f"Titles can have at most {MAX_TITLE} characters.")
    return title


def automatic_title(messages: list[MessageIn]) -> str | None:
    """The first nonblank user text in the batch, cut to 60 characters."""
    for message in messages:
        title = collapse(message.content)
        if message.role == "user" and title:
            return title if len(title) <= AUTO_TITLE else title[:AUTO_TITLE].strip() + "…"
    return None


def recent_limit(raw: str | None) -> int:
    """Anything outside 1-100 means the default, never an error."""
    if raw is None or not raw.isascii() or not raw.isdigit():
        return DEFAULT_RECENT
    value = int(raw[:10])
    return value if 1 <= value <= MAX_RECENT else DEFAULT_RECENT


def validate_batch(user_id: str, messages: list[MessageIn]) -> None:
    if not 1 <= len(messages) <= MAX_BATCH:
        raise bad_request(f"Send between 1 and {MAX_BATCH} messages.")
    for message in messages:
        if message.role not in ROLES:
            raise bad_request("Message role must be user or assistant.")
        _check_bytes(message.content)
        for artifact in message.artifacts:
            if len(artifact.files) > MAX_FILES:
                raise bad_request(f"A project can have at most {MAX_FILES} files.")
            for file in artifact.files:
                _check_bytes(file.content)
        for attachment in message.attachments:
            require_owned_file(user_id, attachment.file_id)


def require_owned_file(user_id: str, file_id: str) -> None:
    if not file_id.startswith(f"{user_id}/"):
        raise bad_request("The attachment does not belong to this account.")


def _check_bytes(content: str) -> None:
    if len(content.encode()) > MAX_CONTENT_BYTES:
        raise bad_request("The message is too long to save.")

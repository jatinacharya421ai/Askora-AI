"""Upload type detection and private object keys."""

import re
import secrets
from dataclasses import dataclass

PDF = "application/pdf"
IMAGE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
INLINE_TYPES = frozenset({PDF, *IMAGE_EXTENSIONS})
SNIFF_BYTES = 16


def sniff(head: bytes) -> str | None:
    """Identify a file from its first bytes. Names and browser types are ignored."""
    if head.startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def safe_name(name: str) -> str:
    base = re.split(r"[/\\]", name)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip(".-")
    return cleaned[:80].strip(".-") or "file"


def object_key(user_id: str, conversation_id: str, name: str) -> str:
    return f"{user_id}/{conversation_id}/{secrets.token_hex(6)}-{safe_name(name)}"


def display_name(key: str) -> str:
    """The stored name without its random prefix."""
    return key.rsplit("/", 1)[-1].split("-", 1)[-1]


def owned_key(user_id: str, key: str) -> bool:
    parts = key.split("/")
    return (
        len(parts) == 3
        and parts[0] == user_id
        and all(part and part not in (".", "..") for part in parts)
        and "\\" not in key
        and "\x00" not in key
    )


def slug(text: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:50].strip("-") or fallback


@dataclass
class Upload:
    data: bytes
    mime: str
    name: str
    key: str = ""

    @property
    def is_pdf(self) -> bool:
        return self.mime == PDF

    def attachment(self) -> dict[str, str]:
        return {"fileId": self.key, "name": self.name, "mime": self.mime, "kind": "upload"}

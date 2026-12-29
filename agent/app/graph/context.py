"""Shared dependencies and the mutable state of one turn."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, TypedDict

import httpx
from langgraph.runtime import Runtime

from ..clients import AuthClient, ChatClient
from ..config import Settings
from ..limits import Limiter
from ..llm import Models
from ..memory import Memory, Turn
from ..rag import DocumentIndex
from ..storage import Storage
from ..uploads import Upload

log = logging.getLogger("app.turn")
SETTLE_ATTEMPTS = 2
SETTLE_RETRY_SECONDS = 0.2


@dataclass
class Deps:
    settings: Settings
    http: httpx.AsyncClient
    models: Models
    auth: AuthClient
    chat: ChatClient
    limiter: Limiter
    memory: Memory
    storage: Storage
    index: DocumentIndex


class TurnState(TypedDict, total=False):
    """What the graph produces. Each specialist returns the parts it has."""

    agent: str
    content: str
    artifacts: list[dict]
    attachments: list[dict]
    images: list[str]
    sources: list[dict]


@dataclass
class TurnContext:
    """Survives a failed graph, so settlement always knows what is outstanding."""

    deps: Deps
    user_id: str
    conversation_id: str
    prompt: str
    requested: str
    upload: Upload | None = None
    documents: list[dict] = field(default_factory=list)
    history: list[Turn] = field(default_factory=list)
    credits: int | None = None
    reservation_id: str | None = None
    # What the user has seen so far, kept so that a stopped answer can still be saved.
    shown: TurnState = field(default_factory=dict)
    saving: bool = False
    saved: bool = False
    _reserving: asyncio.Task | None = None

    @property
    def question(self) -> str:
        """Models reject an empty message, so describe an upload-only turn."""
        if self.prompt or self.upload is None:
            return self.prompt
        return f"I uploaded a file named {self.upload.name}."

    async def reserve(self, amount: int, reason: str) -> None:
        async def run() -> None:
            reservation = await self.deps.auth.reserve(self.user_id, amount, reason)
            self.reservation_id, self.credits = reservation.id, reservation.credits

        # If the client leaves now, the debit may already have happened. Let the
        # call finish so that settlement can see and refund it.
        self._reserving = asyncio.create_task(run())
        await asyncio.shield(self._reserving)

    async def settle(self, *, commit: bool) -> None:
        """Close the open reservation once. Failures are logged for reconciliation."""
        if self._reserving is not None and not self._reserving.done():
            await asyncio.wait([self._reserving])
        reservation_id, self.reservation_id = self.reservation_id, None
        if reservation_id is None:
            return
        # Settling twice with the same outcome is harmless, so one lost reply is retried.
        for attempt in range(SETTLE_ATTEMPTS):
            try:
                if commit:
                    await self.deps.auth.commit(reservation_id)
                else:
                    self.credits = await self.deps.auth.refund(reservation_id)
                return
            except Exception:
                if attempt == SETTLE_ATTEMPTS - 1:
                    fields = {"reservation": reservation_id, "outcome": "commit" if commit else "refund"}
                    log.exception("settlement failed", extra={"fields": fields})
                else:
                    await asyncio.sleep(SETTLE_RETRY_SECONDS)


TurnRuntime = Runtime[TurnContext]


def emit(runtime: TurnRuntime, event: str, data: dict[str, Any]) -> None:
    _remember(runtime.context.shown, event, data)
    runtime.stream_writer({"event": event, "data": data})


def _remember(shown: TurnState, event: str, data: dict[str, Any]) -> None:
    if event == "token":
        shown["content"] = shown.get("content", "") + data["text"]
    elif event == "meta":
        shown["agent"] = data["agent"]
    elif event == "sources":
        shown["sources"], shown["images"] = data["sources"], data["images"]
    elif event == "artifact":
        shown.setdefault("artifacts", []).append(data["artifact"])
    elif event == "attachment":
        # The URL is rebuilt from the file ID when the message is read.
        attachment = {key: value for key, value in data["attachment"].items() if key != "url"}
        shown.setdefault("attachments", []).append(attachment)


def emit_text(runtime: TurnRuntime, text: str) -> None:
    if text:
        emit(runtime, "token", {"text": text})


def emit_status(runtime: TurnRuntime, message: str) -> None:
    emit(runtime, "status", {"message": message})

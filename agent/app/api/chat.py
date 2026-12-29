"""T1: one streamed turn, from preflight to settlement."""

import asyncio
import json
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError

from ..costs import TARIFFS, UPLOAD
from ..errors import AgentError, bad_request, busy, internal, is_busy, not_found
from ..graph.context import Deps, TurnContext, TurnState
from ..graph.router import AGENT_NAMES, AUTO
from ..uploads import SNIFF_BYTES, Upload, object_key, sniff
from .deps import DepsDep, UserId

router = APIRouter()
log = logging.getLogger("app.chat")
STOPPED_NOTE = "\n\n*Stopped before the end.*"
_CONVERSATION_ID = re.compile(r"[0-9a-f]{24}")


class TurnResponse(StreamingResponse):
    """Closes the turn even when the client leaves while a frame is being sent."""

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.body_iterator.aclose()


def frame(event: str, data: dict[str, Any]) -> bytes:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # A lone surrogate from a provider must not break the stream.
    return f"event: {event}\ndata: {body}\n\n".encode("utf-8", "replace")


@router.post("/chat")
async def chat(
    request: Request,
    deps: DepsDep,
    user_id: UserId,
    conversation_id: Annotated[str, Form(alias="conversationId")],
    prompt: Annotated[str, Form()] = "",
    agent: Annotated[str, Form()] = "auto",
    file: Annotated[UploadFile | None, File()] = None,
):
    prompt = prompt.replace("\x00", "").strip()
    if len(prompt) > deps.settings.max_prompt_chars:
        raise bad_request(f"Messages can have at most {deps.settings.max_prompt_chars:,} characters.")
    if not prompt and file is None:
        raise bad_request("Type a message or attach a file.")
    if agent not in AGENT_NAMES:
        raise bad_request("Unknown assistant.")
    if not _CONVERSATION_ID.fullmatch(conversation_id):
        raise not_found()
    upload = await _read_upload(deps, file) if file is not None else None
    conversation = await deps.chat.conversation(user_id, conversation_id)
    context = TurnContext(
        deps=deps,
        user_id=user_id,
        conversation_id=conversation_id,
        prompt=prompt,
        requested=agent,
        upload=upload,
        documents=list(conversation.get("documents") or []),
    )
    return TurnResponse(
        run_turn(context, request.app.state.graph),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _read_upload(deps: Deps, file: UploadFile) -> Upload:
    data = await file.read(deps.settings.max_upload_bytes + 1)
    if len(data) > deps.settings.max_upload_bytes:
        raise AgentError(
            413, "too_large", "File too large", f"Files can be at most {deps.settings.max_upload_mb} MB."
        )
    mime = sniff(data[:SNIFF_BYTES])
    if mime is None:
        raise bad_request("Upload a PDF, PNG, JPEG, GIF or WebP file.", "Unsupported file")
    name = re.split(r"[/\\]", (file.filename or "").replace("\x00", ""))[-1].strip()[:200]
    return Upload(data, mime, name or "file")


async def run_turn(ctx: TurnContext, graph) -> AsyncGenerator[bytes]:
    try:
        async for item in _prepare(ctx):
            yield item
        result: TurnState = {}
        async with aclosing(graph.astream({}, context=ctx, stream_mode=["custom", "values"])) as stream:
            async for mode, payload in stream:
                if mode == "custom":
                    yield frame(payload["event"], payload["data"])
                else:
                    result = payload
        # The answer is complete: a disconnect now must not lose it.
        with anyio.CancelScope(shield=True):
            message_id = await _finish(ctx, result)
        yield frame("done", {"messageId": message_id, "credits": ctx.credits, "agent": result["agent"]})
    except (asyncio.CancelledError, GeneratorExit):
        # The user stopped or left. Text already sent is kept and paid for; nothing else is.
        with anyio.CancelScope(shield=True):
            await _finish_early(ctx)
        raise
    except Exception as exc:
        if isinstance(exc, AgentError):
            error = exc
        elif is_busy(exc):
            log.warning("AI provider is busy: %s", type(exc).__name__)
            error = busy()
        else:
            log.exception("turn failed")
            error = internal()
        with anyio.CancelScope(shield=True):
            await ctx.settle(commit=False)
        yield frame("error", {**error.body(), "credits": ctx.credits})


async def _finish_early(ctx: TurnContext) -> None:
    if ctx.saving or not ctx.shown.get("content"):
        await ctx.settle(commit=ctx.saved)  # never save the same turn twice
        return
    try:
        await _finish(ctx, {**ctx.shown, "content": ctx.shown["content"] + STOPPED_NOTE})
    except Exception:
        log.exception("stopped answer was not saved")
        await ctx.settle(commit=False)


async def _check_upload(ctx: TurnContext, upload: Upload) -> None:
    """Reading a file costs storage and AI quota, so check the balance and pace first."""
    expected = ctx.requested if ctx.requested != AUTO else "rag" if upload.is_pdf else "vision"
    if await ctx.deps.auth.balance(ctx.user_id) < TARIFFS[expected].credits:
        raise AgentError(
            402, "insufficient_credits", "Not enough credits", "Add credits to work with this file."
        )
    await ctx.deps.limiter.check(UPLOAD, ctx.user_id)


async def _prepare(ctx: TurnContext) -> AsyncGenerator[bytes]:
    """Store and index an upload, then load earlier turns."""
    if upload := ctx.upload:
        await _check_upload(ctx, upload)
        upload.key = object_key(ctx.user_id, ctx.conversation_id, upload.name)
        await ctx.deps.storage.put(upload.key, upload.data, upload.mime)
        if upload.is_pdf:
            yield frame("status", {"message": f"Reading {upload.name}…"})
            indexed = await ctx.deps.index.ingest(
                ctx.user_id, ctx.conversation_id, upload.key, upload.name, upload.data
            )
            document = {
                "fileId": upload.key,
                "name": upload.name,
                "pages": indexed.pages,
                "chunks": indexed.chunks,
            }
            await ctx.deps.chat.add_document(ctx.user_id, ctx.conversation_id, document)
            ctx.documents.append(document)
    ctx.history = await ctx.deps.memory.load(ctx.user_id, ctx.conversation_id)


async def _finish(ctx: TurnContext, result: TurnState) -> str:
    """Save, then charge, then remember, so nobody pays for an answer that was lost."""
    content = result.get("content", "")
    ctx.saving = True
    saved = await ctx.deps.chat.append(
        ctx.user_id,
        ctx.conversation_id,
        [
            {
                "role": "user",
                "content": ctx.prompt,
                "attachments": [ctx.upload.attachment()] if ctx.upload else [],
            },
            {
                "role": "assistant",
                "content": content,
                "agent": result["agent"],
                "artifacts": result.get("artifacts", []),
                "attachments": result.get("attachments", []),
                "images": result.get("images", []),
                "sources": result.get("sources", []),
            },
        ],
    )
    ctx.saved = True
    await ctx.settle(commit=True)
    try:
        await ctx.deps.memory.append(ctx.conversation_id, ctx.prompt, content)
    except RedisError as exc:
        # The answer is already saved and paid for. The next turn reads it from the database.
        log.warning("memory was not updated: %s", type(exc).__name__)
    return saved[-1]["_id"]

"""Specialists that produce a downloadable file."""

import asyncio
import logging
from urllib.parse import quote

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from ..documents.pdf_builder import build_pdf
from ..documents.ppt_builder import build_deck
from ..documents.specs import DeckSpec, ReportSpec
from ..errors import AgentError
from ..graph.context import TurnContext, TurnRuntime, TurnState, emit, emit_status, emit_text
from ..uploads import IMAGE_EXTENSIONS, PDF, SNIFF_BYTES, object_key, slug, sniff
from .common import text_of

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
ATTEMPTS = 2
INTRO_CHARS = 300
IMAGE_PROMPT_CHARS = 500
MAX_IMAGE_BYTES = 10 * 1024 * 1024
log = logging.getLogger("app.files")

REPORT_SYSTEM = """Write the content of a professional report on the user's topic.
Give a title, a short subtitle, an introduction, 4 to 7 sections and a conclusion. Each section has
a heading and one or more paragraphs or bullets. Use plain text without Markdown. Do not invent
statistics or sources."""

DECK_SYSTEM = """Write the content of a presentation on the user's topic.
Give a title, a subtitle and 7 to 9 slides, unless the user asks for another number. Most slides
have type "bullets" with 3 to 5 short bullets. Include one slide of type "stats" with 3 or 4 items,
each with a short value and a label, and finish with one slide of type "conclusion" whose bullets are
the key takeaways. Use plain text without Markdown. Do not invent precise statistics."""

IMAGE_SYSTEM = """Rewrite the user's request as one vivid image description of about 60 words.
Cover subject, setting, style, lighting and composition. Reply with the description only."""


async def make_pdf(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx = runtime.context
    emit_status(runtime, "Writing your report…")
    spec = await _outline(ctx, ReportSpec, REPORT_SYSTEM)
    emit_status(runtime, "Laying out the PDF…")
    data = await asyncio.to_thread(build_pdf, spec)
    attachment, url = await _store(runtime, data, PDF, f"{slug(spec.title, 'document')}.pdf")
    headings = "\n".join(f"- {section.heading}" for section in spec.sections)
    intro = spec.introduction[:INTRO_CHARS] + ("…" if len(spec.introduction) > INTRO_CHARS else "")
    content = f"**{spec.title}**\n\n{intro}\n\n{headings}\n\n[Download the PDF]({url})"
    emit_text(runtime, content)
    return {"content": content, "attachments": [attachment]}


async def make_slides(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx = runtime.context
    emit_status(runtime, "Planning your slides…")
    spec = await _outline(ctx, DeckSpec, DECK_SYSTEM)
    emit_status(runtime, "Designing the deck…")
    data = await asyncio.to_thread(build_deck, spec)
    attachment, url = await _store(runtime, data, PPTX, f"{slug(spec.title, 'presentation')}.pptx")
    outline = "\n".join(f"{number}. {slide.title}" for number, slide in enumerate(spec.slides, start=2))
    total = len(spec.slides) + 1
    content = f"**{spec.title}** · {total} slides\n\n1. Title\n{outline}\n\n[Download the slides]({url})"
    emit_text(runtime, content)
    return {"content": content, "attachments": [attachment]}


async def make_image(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx = runtime.context
    emit_status(runtime, "Imagining the picture…")
    model = ctx.deps.models.chat(ctx.deps.settings.chat_model, 0.8, 1024)
    reply = await model.ainvoke([SystemMessage(IMAGE_SYSTEM), HumanMessage(ctx.question)])
    description = " ".join(text_of(reply.content).split()).strip("\"'“”‘’ ")[:IMAGE_PROMPT_CHARS]
    description = description or ctx.question[:IMAGE_PROMPT_CHARS]
    emit_status(runtime, "Painting…")
    data = await _fetch_image(ctx, description)
    mime = sniff(data[:SNIFF_BYTES])
    if mime not in IMAGE_EXTENSIONS:
        raise _image_failed("unrecognized bytes")
    name = f"{slug(ctx.question, 'image')}.{IMAGE_EXTENSIONS[mime]}"
    attachment, url = await _store(runtime, data, mime, name)
    alt = description.replace("[", "(").replace("]", ")")
    content = f"![{alt}]({url})\n\n*{description}*\n\n[Download the image]({url})"
    emit_text(runtime, content)
    return {"content": content, "attachments": [attachment]}


async def _outline[T: BaseModel](ctx: TurnContext, schema: type[T], system: str) -> T:
    """Ask twice at most: only an invalid outline is retried, not an outage."""
    model = ctx.deps.models.structured(ctx.deps.settings.documents_model, schema, 0.4, 6000)
    for attempt in range(ATTEMPTS):
        try:
            spec = await model.ainvoke([SystemMessage(system), HumanMessage(ctx.question)])
            if isinstance(spec, schema):
                return spec
        except ValueError as exc:  # includes validation and output-parser errors
            log.warning("invalid outline, attempt %s: %s", attempt + 1, type(exc).__name__)
    raise AgentError(
        502,
        "generation_failed",
        "The document could not be made",
        "The outline was not usable. Please try again.",
    )


async def _store(runtime: TurnRuntime, data: bytes, mime: str, name: str) -> tuple[dict, str]:
    """Save first, then announce. The URL is sent but not saved with the message."""
    ctx = runtime.context
    key = object_key(ctx.user_id, ctx.conversation_id, name)
    await ctx.deps.storage.put(key, data, mime)
    attachment = {"fileId": key, "name": name, "mime": mime, "kind": "generated"}
    url = f"/api/files/{key}"
    emit(runtime, "attachment", {"attachment": {**attachment, "url": url}})
    return attachment, url


async def _fetch_image(ctx: TurnContext, description: str) -> bytes:
    url = ctx.deps.settings.image_api_url.replace("{prompt}", quote(description, safe=""))
    data = bytearray()
    try:
        async with ctx.deps.http.stream("GET", url, follow_redirects=True, timeout=120) as response:
            if response.status_code != 200:
                raise _image_failed(f"status {response.status_code}")
            async for chunk in response.aiter_bytes():
                data += chunk
                if len(data) > MAX_IMAGE_BYTES:
                    raise _image_failed("too large")
    except httpx.HTTPError as exc:
        raise _image_failed(type(exc).__name__) from exc
    return bytes(data)


def _image_failed(reason: str) -> AgentError:
    log.error("image generation failed: %s", reason)
    return AgentError(502, "image_failed", "The image could not be made", "Please try again in a moment.")

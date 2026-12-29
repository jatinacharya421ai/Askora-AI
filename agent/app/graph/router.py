"""Choose one specialist, then check quotas and reserve its price."""

import logging
from enum import StrEnum

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from ..costs import TARIFFS
from ..errors import bad_request, busy, is_busy
from .context import TurnContext, TurnRuntime, TurnState, emit

log = logging.getLogger("app.router")
AUTO = "auto"
AGENT_NAMES = frozenset({AUTO, *TARIFFS})
CLASSIFY_CHARS = 2000
RECENT_DOCUMENTS = 5


class Route(StrEnum):
    chat = "chat"
    search = "search"
    coding = "coding"
    pdf = "pdf"
    ppt = "ppt"
    image = "image"
    rag = "rag"


class RouteChoice(BaseModel):
    """The specialist that should answer."""

    agent: Route = Field(description="The single best specialist for the request")


INSTRUCTIONS = """Pick the one specialist that should handle the user's request.
- chat: conversation, writing, explanations, maths and anything unclear
- search: needs current facts, news, prices or web sources
- coding: write, fix, review or explain code, or build a web page or small project
- pdf: create a downloadable PDF report or document
- ppt: create a downloadable slide deck or presentation
- image: generate a new picture
- rag: a question about the uploaded documents listed below
Choose pdf or ppt only when the user wants a file made. Choose rag only when documents are listed."""


async def route(state: TurnState, runtime: TurnRuntime) -> TurnState:
    agent = await choose(runtime.context)
    emit(runtime, "meta", {"agent": agent, "cost": TARIFFS[agent].credits})
    return {"agent": agent}


async def choose(ctx: TurnContext) -> str:
    image_attached = ctx.upload is not None and not ctx.upload.is_pdf
    if ctx.requested != AUTO:
        if ctx.requested == "vision" and not image_attached:
            raise bad_request("Attach an image to this message first.", "No image attached")
        if ctx.requested == "rag" and not ctx.documents:
            raise bad_request("Upload a PDF to this chat first.", "No document to read")
        return ctx.requested
    if ctx.upload is not None:
        return "vision" if image_attached else "rag"
    return await _classify(ctx)


async def _classify(ctx: TurnContext) -> str:
    names = [document["name"] for document in ctx.documents[-RECENT_DOCUMENTS:]]
    listing = "\n\nUploaded documents: " + (", ".join(names) if names else "none")
    try:
        model = ctx.deps.models.structured(ctx.deps.settings.router_model, RouteChoice, 0, 1024)
        choice = await model.ainvoke(
            [SystemMessage(INSTRUCTIONS + listing), HumanMessage(ctx.prompt[:CLASSIFY_CHARS])]
        )
        agent = choice.agent.value
    except Exception as exc:
        if is_busy(exc):
            raise busy() from exc  # guessing would answer, and charge for, the wrong thing
        log.warning("classification failed, using chat: %s", type(exc).__name__)
        return "chat"
    return "chat" if agent == "rag" and not ctx.documents else agent


async def guard(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx, agent = runtime.context, state["agent"]
    await ctx.deps.limiter.check(agent, ctx.user_id)
    await ctx.reserve(TARIFFS[agent].credits, agent)
    return {}

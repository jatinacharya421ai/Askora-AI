"""Message building and chunk handling shared by the text specialists."""

from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable

from ..graph.context import TurnRuntime, emit_text
from ..memory import Turn

STYLE = (
    "Answer in clear Markdown, in the language the user writes in. "
    "Write maths in plain text such as 17 × 23 = 391, never in LaTeX."
)


def text_of(content: Any) -> str:
    """Providers send either a string or a list of typed blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block if isinstance(block, str) else block.get("text", "")
            for block in content
            if isinstance(block, str) or (isinstance(block, dict) and block.get("type", "text") == "text")
        )
    return ""


def build_messages(system: str, history: list[Turn], limit: int, prompt: str) -> list[BaseMessage]:
    """History excludes the current prompt, which is always the last message."""
    roles = {"user": HumanMessage, "assistant": AIMessage}
    past = [
        roles[turn["role"]](turn["content"])
        for turn in history[-limit:]
        if turn["role"] in roles and turn["content"].strip()
    ]
    return [SystemMessage(system), *past, HumanMessage(prompt)]


async def stream_text(model: Runnable, messages: list[BaseMessage]) -> AsyncIterator[str]:
    async for chunk in model.astream(messages):
        if text := text_of(chunk.content):
            yield text


async def stream_answer(runtime: TurnRuntime, model: Runnable, messages: list[BaseMessage]) -> str:
    """Send text as it arrives and return exactly what was sent."""
    parts: list[str] = []
    async for text in stream_text(model, messages):
        parts.append(text)
        emit_text(runtime, text)
    return "".join(parts)

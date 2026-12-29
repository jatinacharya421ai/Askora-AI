from ..graph.context import TurnRuntime, TurnState
from .common import STYLE, build_messages, stream_answer

HISTORY = 12
SYSTEM = f"You are Askora AI, a helpful and accurate assistant. {STYLE} Say so when you are not sure."


async def answer(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx = runtime.context
    model = ctx.deps.models.chat(ctx.deps.settings.chat_model, 0.5)
    messages = build_messages(SYSTEM, ctx.history, HISTORY, ctx.question)
    return {"content": await stream_answer(runtime, model, messages)}

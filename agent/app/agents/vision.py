import base64

from langchain_core.messages import HumanMessage, SystemMessage

from ..errors import bad_request
from ..graph.context import TurnRuntime, TurnState
from .common import STYLE, stream_answer

DEFAULT_PROMPT = "Describe this image in detail, including any visible text."
SYSTEM = f"You explain images accurately. {STYLE} Say when something is unclear instead of guessing."


async def answer(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx = runtime.context
    if ctx.upload is None or ctx.upload.is_pdf:
        raise bad_request("Attach an image to this message first.", "No image attached")
    encoded = base64.b64encode(ctx.upload.data).decode()
    message = HumanMessage(
        [
            {"type": "text", "text": ctx.prompt or DEFAULT_PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:{ctx.upload.mime};base64,{encoded}"}},
        ]
    )
    model = ctx.deps.models.with_images(ctx.deps.settings.vision_model, 0.2)
    return {"content": await stream_answer(runtime, model, [SystemMessage(SYSTEM), message])}

"""Demo stand-ins for the AI, search and image providers. Routing, credits, files, document
search and streaming are the real ones. Two words in a prompt help with testing:
"slowly" streams for a long time and "breakdown" fails after some text."""

import asyncio
import io
import math
import re
import zlib

import httpx
from langchain_core.messages import AIMessage, AIMessageChunk
from PIL import Image

from app.documents.specs import DeckSpec, ReportSpec
from app.graph.router import Route, RouteChoice
from app.main import create_app

DIMENSIONS = 768
STOP_WORDS = frozenset(
    "a an and are does for how in is it of on the this to what when which who with".split()
)
KEYWORDS = (
    (Route.ppt, ("slide", "presentation", "deck")),
    (Route.pdf, ("pdf", "report")),
    (Route.image, ("picture", "image", "draw", "watercolour")),
    (Route.coding, ("code", "build", "function", "bug")),
    (Route.search, ("latest", "news", "today", "search")),
    (Route.rag, ("document", "page")),
)
PROJECT = """FILE: index.html
```html
<!doctype html>
<html><head><title>Demo</title><link rel="stylesheet" href="style.css"></head>
<body><main><h1>Demo counter</h1><button id="add">Clicked 0 times</button></main>
<script src="script.js"></script></body></html>
```
FILE: style.css
```css
body { font-family: system-ui; display: grid; place-items: center; min-height: 90vh; }
button { font-size: 1.1rem; padding: 0.6rem 1.2rem; }
```
FILE: script.js
```js
let count = 0
const button = document.getElementById('add')
button.addEventListener('click', () => {
  count += 1
  button.textContent = `Clicked ${count} times`
})
```
"""


def reply_to(system: str, prompt: str) -> str:
    if "Excerpts:" in system:
        name, _, quote = system.partition("Excerpts:")[2].strip().partition("]\n")
        page = name.rpartition("page ")[2]
        return f"Your document says: “{quote.splitlines()[0][:300]}” (page {page})"
    if "Web results:" in system:
        return "This is a sample answer that cites its first [1] and second [2] web results."
    if "image description" in system:
        return f"{prompt[:120]}, soft morning light, wide view"
    if "expert programmer" in system:
        if "build" in prompt.lower():
            return PROJECT
        return "Here is a small example:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nCall `add(2, 3)` to get 5."
    if "slowly" in prompt.lower():
        return " ".join(f"word{number}" for number in range(400))
    return (
        "This is a **sample answer** from demo mode, so no AI provider was called.\n\n"
        f"You wrote: *{' '.join(prompt.split())[:200]}*\n\n"
        "| Part | In demo mode |\n|---|---|\n| Credits, chats and files | Real |\n| Sign-in, AI and payments | Samples |"
    )


class DemoModel:
    def __init__(self, schema=None, picture=False):
        self._schema, self._picture = schema, picture

    @staticmethod
    def _text(message) -> str:
        if isinstance(message.content, str):
            return message.content
        return " ".join(block.get("text", "") for block in message.content)

    async def astream(self, messages):
        prompt = self._text(messages[-1])
        text = (
            "This is a sample description of your image."
            if self._picture
            else reply_to(messages[0].content, prompt)
        )
        for number, piece in enumerate(re.findall(r"\s*\S+\s*?", text)):
            if number == 5 and "breakdown" in prompt.lower():
                raise RuntimeError("requested by the prompt")
            await asyncio.sleep(0.03)
            yield AIMessageChunk(content=piece)

    async def ainvoke(self, messages):
        prompt = self._text(messages[-1])
        if self._schema is None:
            return AIMessage(reply_to(messages[0].content, prompt))
        title = " ".join(prompt.split())[:70] or "Sample"
        if self._schema is RouteChoice:
            words = prompt.lower()
            return RouteChoice(
                agent=next((r for r, keys in KEYWORDS if any(k in words for k in keys)), Route.chat)
            )
        if self._schema is ReportSpec:
            names = ("Background", "Options", "Costs in ₹", "Next steps")
            section = {
                "paragraphs": ["This paragraph is sample text from demo mode. " * 5],
                "bullets": ["First point", "Second point"],
            }
            return ReportSpec(
                title=title, subtitle="Sample report", introduction="A sample introduction.",
                sections=[{"heading": name, **section} for name in names], conclusion="A sample conclusion.",
            )  # fmt: skip
        points = {"bullets": ["A first sample point", "A second sample point", "A third sample point"]}
        stats = [
            {"value": "8", "label": "specialists"},
            {"value": "1", "label": "conversation"},
            {"value": "24/7", "label": "access"},
        ]
        slides = [{"title": f"Topic {n}", **points} for n in range(1, 6)]
        slides += [
            {"type": "stats", "title": "In numbers", "stats": stats},
            {"type": "conclusion", "title": "To remember", **points},
        ]
        return DeckSpec(title=title, subtitle="Sample deck", slides=slides)


class DemoModels:
    def chat(self, spec, temperature, max_tokens=4096):
        return DemoModel()

    def with_images(self, spec, temperature):
        return DemoModel(picture=True)

    def structured(self, spec, schema, temperature, max_tokens):
        return DemoModel(schema)


class DemoEmbedder:
    """Counts words, so passages that share words with a question match it."""

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        vector[0] = 0.01
        for word in set(re.findall(r"\w+", text.lower())) - STOP_WORDS:
            vector[zlib.crc32(word.encode()) % DIMENSIONS] = 1.0
        length = math.hypot(*vector)
        return [value / length for value in vector]

    async def documents(self, texts):
        return [self._vector(text) for text in texts]

    async def query(self, text):
        return self._vector(text)


def sample_picture() -> bytes:
    sky = Image.linear_gradient("L").resize((768, 768))
    picture = Image.merge("RGB", (sky, sky.point(lambda v: 70 + v // 2), sky.point(lambda v: 190 - v // 3)))
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG")
    return buffer.getvalue()


class DemoProviders(httpx.AsyncBaseTransport):
    def __init__(self):
        self._network = httpx.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.tavily.com":
            results = [
                {"title": f"Sample source {n}", "url": f"https://example.com/{n}", "content": "Sample text."}
                for n in (1, 2, 3)
            ]
            return httpx.Response(200, json={"results": results, "images": []})
        if request.url.host == "image.pollinations.ai":
            return httpx.Response(200, content=sample_picture())
        return await self._network.handle_async_request(request)

    async def aclose(self) -> None:
        await self._network.aclose()


def agent():
    return create_app(models=DemoModels(), embedder=DemoEmbedder(), transport=DemoProviders())

"""Code answers as Markdown, or whole projects as files."""

import re
import uuid
from datetime import UTC, datetime

from ..graph.context import TurnRuntime, TurnState, emit, emit_status, emit_text
from .common import STYLE, build_messages, stream_text

HISTORY = 6
MAX_TOKENS = 6000
MAX_FILES = 30
TITLE_CHARS = 60
MARKER = "FILE:"
_HEADER = re.compile(r"^FILE:[ \t]*(\S[^\r\n]*?)[ \t]*\r?$", re.MULTILINE)
_COMPLETE_HEADER = re.compile(r"^FILE:[ \t]*(\S[^\r\n]*?)[ \t]*\r?\n", re.MULTILINE)
_SAFE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,120}")

SYSTEM = f"""You are an expert programmer. {STYLE}
If the user asks you to build a web page, app, game or multi-file project, reply with files only.
Start the reply with the first file and use exactly this form for each one:
FILE: index.html
```html
...full contents...
```
For browser projects use index.html, style.css and script.js with plain HTML, CSS and JavaScript,
no build step and no external files. Write complete files with no placeholders and no other text.
For questions, reviews, fixes or single snippets, answer normally with fenced code blocks."""


async def answer(state: TurnState, runtime: TurnRuntime) -> TurnState:
    ctx = runtime.context
    model = ctx.deps.models.chat(ctx.deps.settings.coding_model, 0.2, MAX_TOKENS)
    messages = build_messages(SYSTEM, ctx.history, HISTORY, ctx.question)
    text, is_project, announced = "", None, 0
    async for piece in stream_text(model, messages):
        text += piece
        if is_project is None:
            is_project = starts_project(text)
            if is_project is False:
                emit_text(runtime, text)  # flush the held-back start once
        elif is_project is False:
            emit_text(runtime, piece)
        if is_project:
            names = _COMPLETE_HEADER.findall(text)
            for name in names[announced:]:
                emit_status(runtime, f"Writing {name[:80]}…")
            announced = len(names)

    if is_project is False:
        return {"content": text}
    files = parse_files(text) if is_project else []
    if not files:
        emit_text(runtime, text)
        return {"content": text}
    artifact = {
        "id": uuid.uuid4().hex,
        "type": "project",
        "title": " ".join(ctx.question.split())[:TITLE_CHARS] or "Project",
        "files": files,
        "createdAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    emit(runtime, "artifact", {"artifact": artifact})
    summary = _summary(files)
    emit_text(runtime, summary)
    return {"content": summary, "artifacts": [artifact]}


def starts_project(text: str) -> bool | None:
    """None while the first characters could still become the file marker."""
    start = text.lstrip()
    if start.startswith(MARKER):
        return True
    return None if MARKER.startswith(start) else False


def parse_files(text: str) -> list[dict[str, str]]:
    """Split file blocks, dropping unsafe and repeated names."""
    headers = list(_HEADER.finditer(text))
    files: dict[str, str] = {}
    for index, header in enumerate(headers):
        name = header[1].strip("`*")
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        if not is_safe_name(name) or name in files or len(files) == MAX_FILES:
            continue
        files[name] = strip_fences(text[header.end() : end])
    return [{"name": name, "content": content} for name, content in files.items()]


def is_safe_name(name: str) -> bool:
    return bool(_SAFE_NAME.fullmatch(name)) and ".." not in name


def strip_fences(block: str) -> str:
    lines = block.strip().splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
        # Ignore anything the model added after the closing fence.
        closing = [i for i, line in enumerate(lines) if line.strip() == "```"]
        if closing:
            lines = lines[: closing[-1]]
    return "\n".join(lines).rstrip() + "\n"


def _summary(files: list[dict[str, str]]) -> str:
    listing = "\n".join(f"- `{file['name']}`" for file in files)
    hint = "\n\nOpen the preview to try it." if any(f["name"] == "index.html" for f in files) else ""
    count = f"{len(files)} file" + ("s" if len(files) > 1 else "")
    return f"Your project is ready, with {count}:\n\n{listing}{hint}"

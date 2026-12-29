import io
import time

import fakeredis
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pptx import Presentation
from pydantic import ValidationError
from pypdf import PdfReader

from app.agents.coding import parse_files, starts_project
from app.agents.common import build_messages, text_of
from app.api.chat import frame
from app.config import Settings
from app.costs import TARIFFS
from app.documents.pdf_builder import build_pdf
from app.documents.ppt_builder import build_deck
from app.documents.specs import DeckSpec, ReportSpec
from app.errors import AgentError
from app.limits import Limiter
from app.llm import Models
from app.rag import chunk_pages, read_pages
from app.uploads import display_name, object_key, owned_key, safe_name, slug, sniff
from tests.conftest import USER, make_pdf, make_settings


def test_prices_and_allowances():
    assert {name: (t.credits, t.per_minute) for name, t in TARIFFS.items()} == {
        "chat": (1, 20), "search": (3, 8), "coding": (5, 6), "pdf": (5, 4),
        "ppt": (5, 4), "image": (5, 3), "vision": (3, 6), "rag": (2, 10),
    }  # fmt: skip


@pytest.mark.parametrize(
    ("head", "mime"),
    [
        (b"%PDF-1.7", "application/pdf"),
        (b"\x89PNG\r\n\x1a\nrest", "image/png"),
        (b"\xff\xd8\xff\xe0", "image/jpeg"),
        (b"GIF87a..", "image/gif"),
        (b"GIF89a..", "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", None),
        (b"MZ\x90\x00", None),
        (b"<html>", None),
        (b"", None),
    ],
)
def test_sniff(head, mime):
    assert sniff(head) == mime


def test_names_and_keys():
    assert safe_name("../../etc/pass wd?.pdf") == "pass-wd-.pdf"
    assert safe_name("C:\\x\\été.pdf") == "t-.pdf"
    assert safe_name("...") == "file"
    assert len(safe_name("a" * 200)) == 80
    key = object_key(USER, "c" * 24, "my file.pdf")
    assert owned_key(USER, key) and display_name(key) == "my-file.pdf"
    assert len(key.split("/")[2].split("-")[0]) == 12
    for bad in (
        "x", f"{USER}/c", f"{USER}/c/d/e", f"{USER}/../x", f"{USER}/c/..", f"{USER}//x",
        f"{USER}/c/a\\b", f"{'b' * 24}/c/x", f"{USER}/./x", f"{USER}/c/",
    ):  # fmt: skip
        assert not owned_key(USER, bad), bad
    assert slug("Q3 Résumé & Plan!", "document") == "q3-r-sum-plan"
    assert slug("हिन्दी", "document") == "document"
    assert len(slug("word " * 40, "x")) <= 50


def test_parse_files_strips_fences_and_unsafe_paths():
    reply = """FILE: index.html
```html
<h1>Hi</h1>
```
FILE: ../secret
```
no
```
FILE: /etc/passwd
x
FILE: index.html
duplicate
FILE: `src/app.js`
```js
const a = "```";
```
Hope this helps!
FILE: plain.txt
no fences here
"""
    files = {f["name"]: f["content"] for f in parse_files(reply)}
    assert files == {
        "index.html": "<h1>Hi</h1>\n",
        "src/app.js": 'const a = "```";\n',
        "plain.txt": "no fences here\n",
    }
    assert parse_files("FILE: ../x\ny") == []
    assert len(parse_files("".join(f"FILE: f{i}.txt\nx\n" for i in range(40)))) == 30
    assert parse_files(f"FILE: {'a' * 121}\nx") and not parse_files(f"FILE: {'a' * 122}\nx")


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", None), ("  \n", None), ("F", None), ("FILE", None), (" FILE:", True), ("FILE: a", True),
     ("Fine", False), ("Sure", False), ("FILES", False)],
)  # fmt: skip
def test_project_marker(text, expected):
    assert starts_project(text) is expected


def test_text_blocks_and_messages():
    assert text_of("a") == "a"
    blocks = ["a", {"type": "text", "text": "b"}, {"type": "reasoning", "reasoning": "no"}, {"text": "c"}]
    assert text_of(blocks) == "abc"
    assert text_of(None) == ""
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": str(i)} for i in range(20)]
    history.append({"role": "user", "content": " "})
    messages = build_messages("sys", history, 5, "now")
    assert [m.content for m in messages] == ["sys", "16", "17", "18", "19", "now"]
    kinds = [type(m) for m in messages]
    assert kinds[0] is SystemMessage and kinds[2] is AIMessage and kinds[-1] is HumanMessage


def test_frame_is_compact_lf_only():
    assert frame("token", {"text": "é\n\n"}) == 'event: token\ndata: {"text":"é\\n\\n"}\n\n'.encode()
    assert frame("token", {"text": "\ud800"}).endswith(b"\n\n")


def test_chunk_pages_keeps_page_numbers():
    chunks = chunk_pages(["", "word " * 500, "x" * 20, "y" * 21])
    assert {c.page for c in chunks} == {2, 4}
    assert all(len(c.text) <= 1000 for c in chunks) and len([c for c in chunks if c.page == 2]) >= 3


def test_unreadable_pdfs():
    assert read_pages(make_pdf("Hello there"))[0] == "Hello there"
    assert len(read_pages(make_pdf(*["x"] * 300))) == 300
    for data in (b"%PDF-1.4 broken", make_pdf("x", password="p"), make_pdf(*["x"] * 301)):
        with pytest.raises(AgentError) as error:
            read_pages(data)
        assert (error.value.status, error.value.code) == (400, "bad_pdf")


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis(decode_responses=True)


@pytest.mark.parametrize("name", [*TARIFFS, "upload"])
async def test_exact_minute_limits(redis, name):
    clock = [1_800_000_000.0]
    limiter = Limiter(redis, 10_000, lambda: clock[0])
    allowed = TARIFFS[name].per_minute if name in TARIFFS else 5
    for _ in range(allowed):
        await limiter.check(name, USER)
    with pytest.raises(AgentError) as error:
        await limiter.check(name, USER)
    assert (error.value.status, error.value.code) == (429, "rate_limited")
    await limiter.check(name, "someone-else")
    clock[0] += 60
    await limiter.check(name, USER)


async def test_daily_cap_is_global_and_resets_at_utc_midnight(redis):
    clock = [1_800_000_000.0]
    limiter = Limiter(redis, 3, lambda: clock[0])
    for user in "abc":
        await limiter.check("chat", user)
    with pytest.raises(AgentError) as error:
        await limiter.check("rag", "d")
    assert (error.value.status, error.value.code) == (503, "daily_cap")
    day = time.strftime("%Y%m%d", time.gmtime(clock[0]))
    assert 25 * 3600 < await redis.ttl(f"daily-budget:{day}") <= 26 * 3600
    clock[0] += 86_400
    await limiter.check("rag", "d")


def report(**changes):
    values = {
        "title": "Growth & <b>Risk</b> ₹",
        "subtitle": 'A "quoted" plan',
        "introduction": "Intro text with <tags> & ampersands. " * 5,
        "sections": [
            {"heading": "First", "paragraphs": ["Body " * 200], "bullets": ["one", "", "two"]},
            {"heading": "Second"},
        ],
        "conclusion": "Done.",
    }
    return ReportSpec(**{**values, **changes})


def test_build_pdf_is_valid():
    reader = PdfReader(io.BytesIO(build_pdf(report())))
    assert len(reader.pages) >= 2
    assert abs(float(reader.pages[0].mediabox.width) - 595.27) < 1
    cover, body = reader.pages[0].extract_text(), reader.pages[1].extract_text()
    assert "<b>Risk</b>" in cover and "Page" not in cover
    assert "<tags> & ampersands" in body and "Askora AI" in body and "Page 2" in body
    everything = "".join(p.extract_text() for p in reader.pages)
    assert "Done." in everything and "one" in everything


def test_report_bounds():
    section = {"heading": "h"}
    report(sections=[section] * 10)
    for sections in ([section], [section] * 11):
        with pytest.raises(ValidationError):
            report(sections=sections)


def test_long_report_does_not_overflow():
    sections = [{"heading": "Long heading " * 20, "paragraphs": ["word " * 1500]}] * 10
    assert len(PdfReader(io.BytesIO(build_pdf(report(title="T" * 400, sections=sections)))).pages) > 10


def test_deck_layouts_and_fallbacks():
    spec = DeckSpec(
        title="Deck",
        subtitle="Sub",
        slides=[
            {"title": "Points", "bullets": [f"b{i}" for i in range(9)]},
            {
                "type": "stats",
                "title": "Numbers",
                "stats": [{"value": f"v{i}", "label": "l"} for i in range(6)],
            },
            {"type": "stats", "title": "Empty stats", "bullets": ["fallback"]},
            {"type": "conclusion", "title": "End", "bullets": [f"c{i}" for i in range(8)]},
        ],
    )
    deck = Presentation(io.BytesIO(build_deck(spec)))
    assert round(deck.slide_width / deck.slide_height, 2) == 1.78
    slides = [[s.text_frame.text for s in slide.shapes if s.has_text_frame] for slide in deck.slides]
    assert len(slides) == 5 and "Deck" in slides[0]
    assert "b5" in slides[1] and "b6" not in slides[1]
    assert "v3" in slides[2] and "v4" not in slides[2]
    assert "fallback" in slides[3]
    assert "c4" in slides[4] and "c5" not in slides[4]
    with pytest.raises(ValidationError):
        DeckSpec(title="x", slides=[{"title": "a"}] * 2)


def test_model_selection(tmp_path):
    settings = make_settings(tmp_path, groq_api_key="g", google_api_key="k", openrouter_api_key="o")
    models = Models(settings)
    groq = models.raw("groq:openai/gpt-oss-120b", 0.5)
    assert (groq.model_name, groq.reasoning_effort, groq.max_tokens) == ("openai/gpt-oss-120b", "low", 4096)
    assert "gemini-x" in models.raw("google:gemini-x", 0.2).model
    assert models.raw("openrouter:a/b:free", 0.2).model_name == "a/b:free"
    first = models.chat("groq:openai/gpt-oss-120b", 0.5)
    assert first is models.chat("groq:openai/gpt-oss-120b", 0.5)
    assert len(first.fallbacks) == 1
    # The fallback model is itself backed by the chat model, but never by itself.
    assert models.chat("groq:openai/gpt-oss-20b", 0.5).fallbacks[0].model_name == "openai/gpt-oss-120b"
    assert len(models.structured("groq:openai/gpt-oss-20b", ReportSpec, 0, 100).fallbacks) == 1
    same = make_settings(tmp_path, google_api_key="k", chat_model="google:x", fallback_model="google:x")
    assert not hasattr(Models(same).chat("google:x", 0.5), "fallbacks")


def test_missing_keys(tmp_path):
    with pytest.raises(AgentError) as error:
        Models(make_settings(tmp_path)).chat("groq:x", 0.5)
    assert (error.value.status, error.value.code) == (503, "not_configured")
    # A Google-only setup works although the default fallback is on Groq.
    assert Models(make_settings(tmp_path, google_api_key="k")).chat("google:gemini-x", 0.5)


def test_storage_settings(tmp_path):
    for bad in ({"storage_backend": "s3"}, {"storage_backend": "gcs", "gcs_bucket": "b"}):
        with pytest.raises(ValidationError):
            make_settings(tmp_path, **bad)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, internal_token="", auth_service_url="http://a", chat_service_url="http://a",
                 redis_url="redis://x")  # fmt: skip

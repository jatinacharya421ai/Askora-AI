"""T1 through FastAPI and the real graph, with fake providers."""

import asyncio
import json

import httpx
import pytest
from redis.exceptions import RedisError

from app.api.chat import run_turn
from app.documents.specs import DeckSpec, ReportSpec
from app.graph.context import TurnContext
from app.graph.router import Route, RouteChoice
from tests.conftest import JPEG, OTHER, PNG, THREAD, USER, make_pdf, names, parse_events, text

REPORT = ReportSpec(
    title="Solar Power",
    introduction="Intro.",
    sections=[{"heading": "One"}, {"heading": "Two"}],
    conclusion="End",
)
DECK = DeckSpec(title="Solar", slides=[{"title": "A", "bullets": ["x"]}] * 3)


def route_to(h, agent):
    h.models.structured_results["RouteChoice"] = [RouteChoice(agent=Route(agent))]


async def test_chat_turn_streams_commits_and_saves(h):
    route_to(h, "chat")
    events = await h.turn("  hi there ")
    assert events == [
        ("meta", {"agent": "chat", "cost": 1}),
        ("token", {"text": "Hel"}),
        ("token", {"text": "lo!"}),
        ("done", {"messageId": f"{1:024x}", "credits": 49, "agent": "chat"}),
    ]
    assert h.services.outcomes == ["committed"]
    user, assistant = h.services.messages
    assert (user["content"], assistant["content"], assistant["agent"]) == ("hi there", "Hello!", "chat")


@pytest.mark.parametrize(
    ("kwargs", "status", "code"),
    [
        ({"prompt": "   "}, 400, "bad_request"),
        ({"prompt": "x" * 8001}, 400, "bad_request"),
        ({"agent": "wizard"}, 400, "bad_request"),
        ({"thread": "nope"}, 404, "not_found"),
        ({"thread": "d" * 24}, 404, "not_found"),
        ({"user": OTHER}, 404, "not_found"),
        ({"file": ("a.pdf", b"MZ not a pdf", "application/pdf")}, 400, "bad_request"),
        ({"file": ("a.pdf", b"", "application/pdf")}, 400, "bad_request"),
    ],
)
async def test_preflight_errors_are_http(h, kwargs, status, code):
    response = await h.post(**kwargs)
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert set(response.json()) == {"status", "code", "title", "message"}
    assert h.services.reservations == {}


async def test_boundaries_and_missing_field(h, make_harness):
    assert names(await h.turn("x" * 8000))[-1] == "done"
    missing = await h.client.post("/chat", data={"prompt": "x"}, headers={"X-User-Id": USER})
    assert missing.status_code == 422 and "detail" in missing.json()
    assert (await h.client.post("/chat", data={"conversationId": THREAD})).status_code == 401
    async with make_harness(max_upload_mb=1) as small:
        limit = 1024 * 1024
        exact = PNG + b"\x00" * (limit - len(PNG))
        assert names(await small.turn("", file=("a.png", exact, "x")))[-1] == "done"
        too_big = await small.post("", file=("a.png", exact + b"\x00", "x"))
        assert (too_big.status_code, too_big.json()["code"]) == (413, "too_large")


async def test_private_access(h):
    denied = await h.client.post("/chat", headers={"X-Internal-Token": "wrong", "X-User-Id": USER})
    assert denied.status_code == 401
    assert (await h.client.get("/openapi.json", headers={"X-Internal-Token": ""})).status_code == 401
    assert (await h.client.get("/openapi.json")).status_code == 200
    assert (await h.client.get("/docs")).status_code == 404


async def test_auto_routing_and_fallbacks(h):
    route_to(h, "search")
    assert (await h.turn("news"))[0] == ("meta", {"agent": "search", "cost": 3})
    route_to(h, "rag")  # suggested without any document
    assert (await h.turn("x"))[0][1]["agent"] == "chat"
    for broken in (RuntimeError("down"), None):
        h.models.structured_results["RouteChoice"] = [broken]
        assert (await h.turn("x"))[0][1]["agent"] == "chat"
    route_to(h, "coding")
    assert (await h.turn("x", file=("a.png", PNG, "x")))[0][1]["agent"] == "vision"
    assert (await h.turn("x", agent="chat", file=("a.png", PNG, "x")))[0][1]["agent"] == "chat"


@pytest.mark.parametrize("agent", ["rag", "vision"])
async def test_explicit_choice_without_its_input(h, agent):
    events = await h.turn("x", agent=agent)
    assert names(events) == ["error"]
    assert (events[0][1]["status"], events[0][1]["credits"]) == (400, None)
    assert h.services.reservations == {}


async def test_history_is_read_before_the_new_turn(h):
    h.services.messages = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(30)
    ]
    await h.turn("latest", agent="chat")
    sent = [m.content for m in h.models.calls[-1][1]]
    assert sent[1:] == [f"m{i}" for i in range(18, 30)] + ["latest"]
    await h.turn("next", agent="coding")
    sent = [m.content for m in h.models.calls[-1][1]]
    assert sent[1:] == ["m26", "m27", "m28", "m29", "latest", "Hello!", "next"]
    key = f"memory:{THREAD}"
    assert await h.redis.llen(key) == 20 and 0 < await h.redis.ttl(key) <= 86_400


async def test_cold_memory_is_not_seeded_with_only_the_new_pair(h):
    await h.turn("one", agent="chat")
    assert await h.redis.exists(f"memory:{THREAD}") == 0
    await h.turn("two", agent="chat")
    cached = [json.loads(i)["content"] for i in await h.redis.lrange(f"memory:{THREAD}", 0, -1)]
    assert cached == ["one", "Hello!", "two", "Hello!"]
    await h.turn("y" * 7000, agent="chat")
    assert len(json.loads(await h.redis.lindex(f"memory:{THREAD}", -2))["content"]) == 6000


async def test_guard_failures_are_streamed(h, make_harness):
    h.services.credits = 0
    events = await h.turn("x", agent="chat")
    assert names(events) == ["meta", "error"]
    assert (events[1][1]["status"], events[1][1]["code"]) == (402, "insufficient_credits")
    assert events[1][1]["title"] == "Not enough credits" and h.services.messages == []
    h.services.credits = 50
    codes = [(await h.turn("x", agent="image"))[-1][0] for _ in range(4)]
    assert codes == ["done"] * 3 + ["error"]
    assert h.services.credits == 35
    async with make_harness(daily_request_cap=1) as capped:
        assert names(await capped.turn("x", agent="chat"))[-1] == "done"
        error = (await capped.turn("x", agent="chat"))[-1][1]
        assert (error["status"], error["code"], len(capped.services.reservations)) == (503, "daily_cap", 1)


async def test_search_cites_sources(h):
    results = [{"title": f"T{i}", "url": f"https://s/{i}", "content": "c" * 3000} for i in range(7)]
    results[1]["title"] = ""
    images = ["http://insecure", *[f"https://i/{i}" for i in range(6)]]
    h.services.tavily = httpx.Response(200, json={"results": results, "images": images})
    events = await h.turn("q" * 500, agent="search")
    assert names(events) == ["meta", "status", "sources", "token", "token", "done"]
    sources = dict(events)["sources"]
    assert len(sources["sources"]) == 5 and sources["sources"][1] == {
        "title": "https://s/1",
        "url": "https://s/1",
    }
    assert sources["images"] == [f"https://i/{i}" for i in range(4)]
    request, body = next(r for r in h.services.requests if r[0].url.host == "api.tavily.com")
    sent = json.loads(body)
    assert request.headers["authorization"] == "Bearer tavily"
    assert (len(sent["query"]), sent["max_results"], sent["search_depth"], sent["include_images"]) == (
        400, 5, "basic", True,
    )  # fmt: skip
    prompt = h.models.calls[-1][1][0].content
    assert "[5] T4" in prompt and "c" * 1500 in prompt and "c" * 1501 not in prompt
    assert h.services.messages[-1]["sources"] == sources["sources"]


@pytest.mark.parametrize(
    "outcome", [httpx.Response(500), httpx.ConnectTimeout("x"), httpx.Response(200, text="oops")]
)
async def test_search_failure_refunds(h, outcome):
    h.services.tavily = outcome
    events = await h.turn("x", agent="search")
    error = events[-1][1]
    assert (events[-1][0], error["code"], error["status"], error["credits"]) == (
        "error",
        "search_failed",
        502,
        50,
    )
    assert h.services.outcomes == ["refunded"] and h.services.messages == []


async def test_search_without_a_key(make_harness):
    async with make_harness(tavily_api_key="") as h:
        error = (await h.turn("x", agent="search"))[-1][1]
        assert (error["status"], error["code"], h.services.credits) == (503, "not_configured", 50)


async def test_coding_project_and_prose(h):
    h.models.text = [
        "FI",
        "LE: index",
        ".html\n```html\n<p>1</p>\n```\nFILE: ",
        "style.css\n```css\np{}\n```",
    ]
    events = await h.turn("build   a page " + "z" * 80, agent="coding")
    assert names(events) == ["meta", "status", "status", "artifact", "token", "done"]
    assert [d["message"] for n, d in events if n == "status"] == ["Writing index.html…", "Writing style.css…"]
    artifact = dict(events)["artifact"]["artifact"]
    assert artifact["type"] == "project" and len(artifact["id"]) == 32 and len(artifact["title"]) == 60
    assert artifact["files"] == [
        {"name": "index.html", "content": "<p>1</p>\n"},
        {"name": "style.css", "content": "p{}\n"},
    ]
    assert "<p>1</p>" not in text(events)
    saved = h.services.messages[-1]
    assert saved["artifacts"] == [artifact] and saved["content"] == text(events)

    for pieces in (["Fi", "ne: use a loop"], ["FIL"], ["FILE: ../bad\nx"]):
        h.models.text = pieces
        events = await h.turn("explain", agent="coding")
        assert text(events) == "".join(pieces) and "artifact" not in names(events)


async def test_pdf_upload_is_indexed_then_answered(h):
    data = make_pdf("The budget for next year is large.", "The holiday plan covers many weeks.")
    events = await h.turn("budget?", file=("My plan.pdf", data, "text/plain"))
    assert names(events) == ["status", "meta", "status", "sources", "token", "token", "done"]
    assert events[1][1] == {"agent": "rag", "cost": 2}
    document = h.services.documents[0]
    assert (document["name"], document["pages"], document["chunks"]) == ("My plan.pdf", 2, 2)
    assert document["fileId"].startswith(f"{USER}/{THREAD}/")
    source = dict(events)["sources"]
    assert source["images"] == []
    assert source["sources"] == [
        {"title": "My plan.pdf, page 1", "url": f"/api/files/{document['fileId']}#page=1"}
    ]
    attachment = h.services.messages[0]["attachments"][0]
    assert attachment == {
        "fileId": document["fileId"], "name": "My plan.pdf", "mime": "application/pdf", "kind": "upload",
    }  # fmt: skip
    download = await h.client.get(f"/files/{document['fileId']}", headers={"X-User-Id": USER})
    assert download.content == data
    day = [k for k in await h.redis.keys("daily-budget:*")]
    assert await h.redis.get(day[0]) == "2"  # the upload check and the answer

    before = len(h.embedder.batches)
    follow_up = await h.turn("holiday?", agent="rag")
    assert "page 2" in dict(follow_up)["sources"]["sources"][0]["title"]
    assert len(h.embedder.batches) == before
    calls = len(h.models.calls)
    missed = await h.turn("engine?", agent="rag")
    assert "couldn't find" in text(missed) and "sources" not in names(missed)
    assert len(h.models.calls) == calls and h.services.credits == 44


@pytest.mark.parametrize(
    ("data", "code"),
    [(b"%PDF-1.4 junk", "bad_pdf"), (make_pdf("x", password="p"), "bad_pdf"), (make_pdf("", ""), "no_text")],
)
async def test_unusable_pdf_is_not_charged(h, data, code):
    events = await h.turn("x", file=("a.pdf", data, "x"))
    assert names(events) == ["status", "error"]
    assert (events[-1][1]["status"], events[-1][1]["code"]) == (400, code)
    assert h.services.reservations == {} and h.services.documents == []


async def test_retrieval_never_crosses_owners_or_threads(h):
    index = h.app.state.deps.index
    data = make_pdf("The budget is private and secret.")
    await index.ingest(USER, THREAD, "f1", "same.pdf", data)
    await index.ingest(USER, "d" * 24, "f2", "same.pdf", data)
    await index.ingest(OTHER, THREAD, "f3", "same.pdf", data)
    found = await index.search(USER, THREAD, "budget")
    assert [hit.file_id for hit in found] == ["f1"]
    await index.delete(USER, THREAD)
    assert await index.search(USER, THREAD, "budget") == []
    assert [hit.file_id for hit in await index.search(OTHER, THREAD, "budget")] == ["f3"]


async def test_embedding_batches(h, monkeypatch):
    from app import rag

    chunks = [rag.Chunk(1, f"budget number {i}") for i in range(257)]
    monkeypatch.setattr(rag, "chunk_pages", lambda pages: chunks)
    upserts = []
    index = h.app.state.deps.index
    original = index._store._client.upsert

    async def recording(collection, points, **kwargs):
        upserts.append(len(points))
        return await original(collection, points, **kwargs)

    monkeypatch.setattr(index._store._client, "upsert", recording)
    result = await index.ingest(USER, THREAD, "f", "n", make_pdf("x"))
    assert (result.chunks, h.embedder.batches, upserts) == (257, [100, 100, 57], [256, 1])
    assert len(await index.search(USER, THREAD, "budget")) == 6


async def test_vision_sends_the_image(h):
    events = await h.turn("", file=("cat.png", PNG, "x"))
    assert events[0][1] == {"agent": "vision", "cost": 3} and text(events) == "A cat."
    name, messages = h.models.calls[-1]
    prompt, image = messages[-1].content
    assert name.startswith("raw") and prompt["text"].startswith("Describe this image")
    assert image["image_url"]["url"].startswith("data:image/png;base64,iVBORw0KGgo")
    assert h.services.messages[0]["content"] == ""


async def test_documents_are_generated_and_downloadable(h):
    h.models.structured_results = {"ReportSpec": [ValueError("bad"), REPORT], "DeckSpec": [DECK]}
    for agent, magic, name in (("pdf", b"%PDF-", "solar-power.pdf"), ("ppt", b"PK", "solar.pptx")):
        events = await h.turn("solar", agent=agent)
        assert names(events) == ["meta", "status", "status", "attachment", "token", "done"]
        attachment = dict(events)["attachment"]["attachment"]
        assert (attachment["name"], attachment["kind"]) == (name, "generated")
        assert f"({attachment['url']})" in text(events)
        saved = h.services.messages[-1]["attachments"][0]
        assert saved == {k: v for k, v in attachment.items() if k != "url"}
        path = attachment["url"].removeprefix("/api")
        download = await h.client.get(path, headers={"X-User-Id": USER})
        assert download.content.startswith(magic)
    assert "4 slides" in h.services.messages[-1]["content"]


async def test_invalid_outline_twice_refunds(h):
    h.models.structured_results = {"ReportSpec": [ValueError("bad"), None]}
    error = (await h.turn("x", agent="pdf"))[-1][1]
    assert (error["status"], error["code"], error["credits"]) == (502, "generation_failed", 50)


async def test_image_generation(h):
    h.models.text = ['"A [red] fox, ', 'at dawn"']
    events = await h.turn("Fox!", agent="image")
    attachment = dict(events)["attachment"]["attachment"]
    assert (attachment["name"], attachment["mime"]) == ("fox.jpg", "image/jpeg")
    assert "*A [red] fox, at dawn*" in text(events) and "![A (red) fox" in text(events)
    request = next(r for r, _ in h.services.requests if r.url.host == "images")
    assert request.url.raw_path == b"/prompt/A%20%5Bred%5D%20fox%2C%20at%20dawn?model=flux"


@pytest.mark.parametrize(
    "outcome",
    [
        httpx.Response(200, content=b"<html>error</html>"),
        httpx.Response(200, content=JPEG + b"\x00" * (10 * 1024 * 1024)),
        httpx.Response(500),
        httpx.ReadTimeout("slow"),
    ],
)
async def test_image_failures_refund(h, outcome):
    h.services.image = outcome
    events = await h.turn("x", agent="image")
    assert (events[-1][1]["code"], events[-1][1]["credits"]) == ("image_failed", 50)
    assert "attachment" not in names(events)


class RateLimitedError(Exception):
    code = 429


async def test_a_busy_provider_is_reported_and_never_guessed_around(h):
    h.models.text = [RateLimitedError("quota detail")]
    events = await h.turn("x", agent="chat")
    assert (events[-1][1]["code"], events[-1][1]["credits"]) == ("ai_busy", 50)
    assert "quota detail" not in json.dumps(events)
    wrapped = RuntimeError("wrapped")
    wrapped.__cause__ = RateLimitedError("x")
    h.models.structured_results["RouteChoice"] = [wrapped]
    h.models.text = ["Hello"]
    events = await h.turn("draw a cat")
    assert names(events) == ["error"] and events[0][1]["code"] == "ai_busy"
    assert h.services.messages == [] and h.services.outcomes == ["refunded"]


async def test_failure_after_text_refunds(h):
    h.models.text = ["partial", RuntimeError("provider detail")]
    events = await h.turn("x", agent="chat")
    assert names(events) == ["meta", "token", "error"]
    assert (events[-1][1]["code"], events[-1][1]["credits"]) == ("internal", 50)
    assert "provider detail" not in json.dumps(events) and h.services.messages == []


async def test_settlement_and_save_failures(h):
    h.services.fail = {"commit"}
    assert names(await h.turn("x", agent="chat"))[-1] == "done"
    h.services.fail = {"commit once"}
    assert names(await h.turn("x", agent="chat"))[-1] == "done"
    h.services.fail = {"append"}
    events = await h.turn("x", agent="chat")
    # An answer that could not be saved is never paid for.
    assert (events[-1][0], events[-1][1]["credits"]) == ("error", 48)
    assert h.services.outcomes == ["reserved", "committed", "refunded"]
    h.services.fail = {"refund"}
    h.models.text = [RuntimeError("x")]
    assert (await h.turn("x", agent="chat"))[-1][1]["credits"] == 47


async def test_saved_answer_survives_a_memory_outage(h, monkeypatch):
    async def down(*_):
        raise RedisError("down")

    monkeypatch.setattr(h.app.state.deps.memory, "append", down)
    assert names(await h.turn("x", agent="chat"))[-1] == "done"
    assert h.services.outcomes == ["committed"] and len(h.services.messages) == 2


async def test_uploads_need_credits_first(h):
    h.services.credits = 1
    for file in (("a.pdf", make_pdf("Text."), "x"), ("a.png", PNG, "x")):
        events = await h.turn("x", file=file)
        assert names(events) == ["error"] and events[0][1]["code"] == "insufficient_credits"
    assert h.services.documents == [] and h.embedder.batches == []
    assert not list(h.app.state.deps.settings.storage_dir.rglob("*.p*"))


def start_turn(h, agent, prompt="x"):
    context = TurnContext(
        deps=h.app.state.deps, user_id=USER, conversation_id=THREAD, prompt=prompt, requested=agent
    )
    frames = []

    async def consume():
        async for item in run_turn(context, h.app.state.graph):
            frames.append(parse_events(item)[0][0])

    return context, frames, asyncio.create_task(consume())


async def wait_for(condition):
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110 - polls plain attributes
            await asyncio.sleep(0.005)


@pytest.mark.parametrize(("pieces", "outcome"), [([], "refunded"), (["one"], "committed")])
async def test_cancellation_charges_only_for_text(h, pieces, outcome):
    h.models.text = [*pieces, asyncio.Event()]
    _, frames, task = start_turn(h, "chat")
    await wait_for(lambda: len(frames) == 1 + len(pieces) and h.services.reservations)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert h.services.outcomes == [outcome]
    if not pieces:
        assert h.services.messages == []
        return
    question, answer = h.services.messages
    assert (question["content"], answer["agent"]) == ("x", "chat")
    assert answer["content"] == "one\n\n*Stopped before the end.*"


async def test_stopped_answer_that_cannot_be_saved_is_refunded(h):
    h.models.text = ["one", asyncio.Event()]
    h.services.fail = {"append"}
    _, frames, task = start_turn(h, "chat")
    await wait_for(lambda: "token" in frames)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert h.services.outcomes == ["refunded"] and h.services.credits == 50


async def test_stop_while_saving_never_saves_twice(h):
    gate, entered = asyncio.Event(), asyncio.Event()

    async def slow(request):
        reply = await h.services(request)
        if request.method == "POST" and request.url.path.endswith("/messages"):
            entered.set()
            await gate.wait()
        return reply

    h.app.state.deps.http._transport = httpx.MockTransport(slow)
    _, _, task = start_turn(h, "chat")
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(h.services.messages) == 2 and h.services.outcomes == ["refunded"]


async def test_cancellation_after_status_only_refunds(h, monkeypatch):
    gate = asyncio.Event()
    original = h.services._outcome

    async def slow(request):
        if request.url.host == "api.tavily.com":
            await gate.wait()
        return await h.services(request)

    assert original
    h.app.state.deps.http._transport = httpx.MockTransport(slow)
    _, frames, task = start_turn(h, "search")
    await wait_for(lambda: "status" in frames)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert h.services.outcomes == ["refunded"]


async def test_cancellation_during_reserve_still_refunds(h):
    gate, entered = asyncio.Event(), asyncio.Event()

    async def slow(request):
        reply = await h.services(request)
        if request.url.path.endswith("/reserve"):
            entered.set()  # the debit has happened but the reply has not arrived
            await gate.wait()
        return reply

    h.app.state.deps.http._transport = httpx.MockTransport(slow)
    _, _, task = start_turn(h, "chat")
    await entered.wait()
    task.cancel()
    await asyncio.sleep(0.02)
    gate.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert h.services.outcomes == ["refunded"] and h.services.credits == 50


async def test_closing_a_paused_stream_settles(h):
    """The client can leave while a frame is being sent, when nothing is awaiting."""
    h.models.text = ["one", asyncio.Event()]
    context = TurnContext(
        deps=h.app.state.deps, user_id=USER, conversation_id=THREAD, prompt="x", requested="chat"
    )
    stream = run_turn(context, h.app.state.graph)
    await anext(stream)
    await anext(stream)
    await stream.aclose()
    assert h.services.outcomes == ["committed"]


async def test_files_are_private(h):
    deps = h.app.state.deps
    key = f"{USER}/{THREAD}/0123456789ab-a.pdf"
    await deps.storage.put(key, b"0123456789", "application/pdf")
    mine = {"X-User-Id": USER}
    assert (await h.client.get(f"/files/{key}", headers=mine)).content == b"0123456789"
    part = await h.client.get(f"/files/{key}", headers={**mine, "Range": "bytes=2-4"})
    assert (part.status_code, part.content) == (206, b"234")
    bad = await h.client.get(f"/files/{key}", headers={**mine, "Range": "bytes=50-"})
    assert bad.status_code == 416
    for path, user in ((key, OTHER), (key + "x", USER), (f"{USER}/x", USER)):
        missing = await h.client.get(f"/files/{path}", headers={"X-User-Id": user})
        assert missing.status_code == 404
        assert missing.json() == {"code": "not_found", "message": "File not found."}


async def test_delete_removes_every_asset(h):
    data = make_pdf("The budget for next year is large.")
    await h.turn("budget", file=("a.pdf", data, "x"))
    await h.turn("again", agent="chat")
    deps = h.app.state.deps
    key = h.services.documents[0]["fileId"]
    path = f"/internal/users/{USER}/conversations/{THREAD}"
    for _ in range(2):
        response = await h.client.delete(path)
        assert (response.status_code, response.content) == (204, b"")
    assert await deps.storage.response(key) is None
    assert await deps.index.search(USER, THREAD, "budget") == []
    assert not await h.redis.exists(f"memory:{THREAD}")


async def test_keepalive_reports_failures(h):
    open_call = {"X-Internal-Token": ""}
    healthy = await h.client.post("/internal/keepalive", json={}, headers=open_call)
    assert (healthy.status_code, healthy.json()) == (200, {"vectors": "ok", "redis": "ok", "mongodb": "ok"})
    h.services.fail = {"keepalive"}
    failed = await h.client.post("/internal/keepalive", headers=open_call)
    assert (failed.status_code, failed.json()["mongodb"], failed.json()["redis"]) == (503, "error", "ok")

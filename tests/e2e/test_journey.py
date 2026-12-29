"""Uses the running demo stack through its public address, as a browser would.

Start it first (see compose.demo.yaml), then: uv run --with httpx --with pytest pytest tests/e2e"""

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from itertools import pairwise

import httpx
import pytest

BASE = os.environ.get("E2E_URL", "http://localhost:8000")
CHATS = "/api/chat/conversations"


def pdf(line: str) -> bytes:
    """A minimal one-page PDF."""
    text = f"BT /F1 12 Tf 40 780 Td ({line}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(text), text),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    trailer = b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + trailer


class Person:
    def __init__(self):
        self.http = httpx.Client(base_url=BASE, headers={"X-Requested-With": "XMLHttpRequest"}, timeout=60)
        login = self.http.post("/api/auth/login", json={"idToken": f"demo:{uuid.uuid4().hex}"})
        assert login.status_code == 200, login.text

    @property
    def credits(self):
        return self.http.get("/api/me").json()["user"]["credits"]

    def new_chat(self):
        return self.http.post(CHATS).json()["_id"]

    def messages(self, chat):
        return self.http.get(f"{CHATS}/{chat}/messages").json()

    def stream(self, chat, prompt, agent="auto", file=None):
        """Yields (event, data, seconds since the request)."""
        start = time.monotonic()
        form = {"conversationId": chat, "prompt": prompt, "agent": agent}
        with self.http.stream(
            "POST", "/api/agent/chat", data=form, files={"file": file} if file else None
        ) as reply:
            assert reply.status_code == 200, reply.read()
            buffer = ""
            for text in reply.iter_text():
                buffer += text
                while "\n\n" in buffer:
                    block, buffer = buffer.split("\n\n", 1)
                    event, data = block.split("\n", 1)
                    yield event[7:], json.loads(data[6:]), time.monotonic() - start

    def ask(self, *args, **kwargs):
        return [(event, data) for event, data, _ in self.stream(*args, **kwargs)]


@pytest.fixture
def person():
    someone = Person()
    yield someone
    someone.http.close()


def test_worked_credit_scenario(person):
    assert person.credits == 50
    chat = person.new_chat()
    assert person.ask(chat, "hello there")[-1][1]["credits"] == 49
    lease = ("lease.pdf", pdf("The security deposit is forty thousand rupees."), "application/pdf")
    answer = person.ask(chat, "What is the security deposit?", file=lease)
    assert answer[-1][1]["credits"] == 47
    source = dict(answer)["sources"]["sources"][0]
    assert source["title"] == "lease.pdf, page 1"
    assert person.ask(chat, "security deposit rupees?", agent="rag")[-1][1]["credits"] == 45
    event, error = person.ask(chat, "breakdown please", agent="chat")[-1]
    assert (event, error["credits"]) == ("error", 45)
    report = person.ask(chat, "Solar power", agent="pdf")
    assert report[-1][1]["credits"] == 40

    placed = person.http.post("/api/billing/orders", json={"plan": "starter"})
    assert placed.status_code == 201
    order = placed.json()["order"]["id"]
    payment = f"pay_{order}"
    signature = hmac.new(b"demo-secret", f"{order}|{payment}".encode(), hashlib.sha256).hexdigest()
    paid = {"razorpay_order_id": order, "razorpay_payment_id": payment, "razorpay_signature": signature}
    forged = person.http.post("/api/billing/verify", json={**paid, "razorpay_signature": "0" * 64})
    assert forged.status_code == 400
    for _ in range(2):  # a repeated confirmation grants once
        assert person.http.post("/api/billing/verify", json=paid).status_code == 200
    user = person.http.get("/api/me").json()["user"]
    assert (user["credits"], user["totalCredits"], user["plan"]) == (540, 550, "starter")

    saved = person.messages(chat)
    assert len(saved) == 8
    assert person.http.get(CHATS).json()[0]["title"] == "hello there"
    download = person.http.get(f"/api/files/{saved[-1]['attachments'][0]['fileId']}")
    assert download.content.startswith(b"%PDF-") and download.headers["content-type"] == "application/pdf"
    assert person.http.get(source["url"].split("#")[0]).content == lease[1]


def test_words_arrive_while_the_answer_is_being_written(person):
    times = [
        seconds for event, _, seconds in person.stream(person.new_chat(), "hi", "chat") if event == "token"
    ]
    assert len(times) > 20
    assert times[-1] - times[0] > 0.5
    gaps = [later - earlier for earlier, later in pairwise(times)]
    assert max(gaps) < 0.5


def test_stopped_answer_is_charged_once_and_saved(person):
    chat = person.new_chat()
    stream = person.stream(chat, "count slowly", "chat")
    for event, _, _ in stream:
        if event == "token":
            break
    stream.close()  # disconnects
    deadline = time.monotonic() + 5
    while person.http.get("/api/me").json()["user"]["credits"] != 49 and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(1)  # would now show a wrong refund or a second save
    question, answer = person.messages(chat)
    assert person.credits == 49 and question["content"] == "count slowly"
    assert answer["content"].startswith("word0") and answer["content"].endswith("*Stopped before the end.*")
    assert person.http.get(CHATS).json()[0]["title"] == "count slowly"


@pytest.mark.parametrize(
    ("prompt", "agent", "cost", "event"),
    [("latest news", "search", 3, "sources"), ("build a counter", "coding", 5, "artifact"),
     ("make slides on rivers", "ppt", 5, "attachment"), ("draw a hill", "image", 5, "attachment")],
)  # fmt: skip
def test_automatic_choice(person, prompt, agent, cost, event):
    events = person.ask(person.new_chat(), prompt)
    assert events[0][1] == {"agent": agent, "cost": cost}
    assert event in dict(events) and events[-1][1]["credits"] == 50 - cost
    if event == "attachment":
        attachment = dict(events)["attachment"]["attachment"]
        assert person.http.get(attachment["url"]).status_code == 200


def test_picture_is_explained(person):
    picture = ("a.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64, "image/png")
    assert person.ask(person.new_chat(), "", file=picture)[0][1] == {"agent": "vision", "cost": 3}


def test_accounts_are_separate_and_deletion_removes_files(person):
    chat = person.new_chat()
    note = ("note.pdf", pdf("The garden opens at nine."), "application/pdf")
    person.ask(chat, "When does the garden open?", file=note)
    file = "/api/files/" + person.messages(chat)[0]["attachments"][0]["fileId"]
    stranger = Person()
    assert stranger.http.get(CHATS).json() == []
    assert stranger.http.get(f"{CHATS}/{chat}/messages").status_code == 404
    assert stranger.http.get(file).status_code == 404
    assert stranger.http.delete(f"{CHATS}/{chat}").status_code == 404
    form = {"conversationId": chat, "prompt": "garden", "agent": "rag"}
    assert stranger.http.post("/api/agent/chat", data=form).status_code == 404
    assert person.http.get(file).status_code == 200
    assert person.http.delete(f"{CHATS}/{chat}").status_code == 204
    assert person.http.get(file).status_code == 404
    assert person.http.get(f"{CHATS}/{chat}/messages").status_code == 404


def test_session_ends_at_logout(person):
    session = dict(person.http.cookies)
    assert person.http.post("/api/auth/logout").status_code == 200
    assert httpx.get(f"{BASE}/api/me", cookies=session).status_code == 401


def test_public_edge():
    with httpx.Client(base_url=BASE) as http:
        page = http.get("/any/page")
        assert page.status_code == 200 and '<div id="root">' in page.text
        assert page.headers["cache-control"] == "no-cache" and page.headers["x-frame-options"] == "DENY"
        script = http.get(re.search(r'src="(/assets/[^"]+)"', page.text)[1])
        assert (
            "immutable" in script.headers["cache-control"] and "javascript" in script.headers["content-type"]
        )
        assert http.get("/assets/missing.js").headers["cache-control"] == "no-cache"
        for path in ("/api", "/api/unknown", "/api/agent/internal/keepalive", "/api/chat/internal/keepalive"):
            assert http.get(path).status_code in (401, 404), path
        blocked = http.post("/api/auth/login", json={"idToken": "demo:x"})
        assert (blocked.status_code, blocked.json()["code"]) == (403, "csrf")
        assert blocked.headers.get_list("x-content-type-options") == ["nosniff"]
        assert (
            http.post(
                "/api/auth/login", json={"idToken": "x"}, headers={"X-Requested-With": "XMLHttpRequest"}
            ).status_code
            == 401
        )

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from askora.chat.schemas import DocumentIn, MessageIn
from askora.shared.errors import ApiError

pytestmark = pytest.mark.integration


def pair(text="question", answer="answer"):
    return [MessageIn(role="user", content=text), MessageIn(role="assistant", content=answer, agent="chat")]


async def missing(awaitable):
    with pytest.raises(ApiError) as error:
        await awaitable
    assert (error.value.status, error.value.code) == (404, "not_found")


async def test_pair_order_title_and_touch(chats, user):
    thread = await chats.create(user.id, "New Chat")
    saved = await chats.append(user.id, thread.id, pair("ñ" * 61))
    assert (saved[1].created_at - saved[0].created_at) == timedelta(milliseconds=1)
    rows = await chats.messages(user.id, thread.id, 500)
    assert [(m.role, m.agent) for m in rows] == [("user", None), ("assistant", "chat")]
    fresh, _ = await chats.get(user.id, thread.id)
    assert fresh.title == "ñ" * 60 + "…" and fresh.updated_at > thread.updated_at


async def test_manual_title_survives_a_racing_turn(chats, user):
    for _ in range(10):
        thread = await chats.create(user.id, "New Chat")
        await asyncio.gather(
            chats.rename(user.id, thread.id, "Mine"), chats.append(user.id, thread.id, pair())
        )
        assert (await chats.get(user.id, thread.id))[0].title == "Mine"


async def test_attachment_only_turn_keeps_the_default_title(chats, user):
    thread = await chats.create(user.id, "New Chat")
    await chats.append(user.id, thread.id, pair(""))
    assert (await chats.get(user.id, thread.id))[0].title == "New Chat"


async def test_history_returns_the_newest_500_in_order(chats, user, sql, clock):
    thread = await chats.create(user.id, "t")
    clock.value = datetime(2026, 1, 1, tzinfo=UTC)
    for start in range(0, 501, 10):
        batch = [MessageIn(role="user", content=str(i)) for i in range(start, min(start + 10, 501))]
        await chats.append(user.id, thread.id, batch)
        clock.value += timedelta(seconds=1)
    rows = await chats.messages(user.id, thread.id, 500)
    assert [m.content for m in rows] == [str(i) for i in range(1, 501)]
    assert [m.content for m in await chats.messages(user.id, thread.id, 2)] == ["499", "500"]
    # Equal timestamps fall back to the ID, the same way in every read.
    await sql("UPDATE chat.messages SET created_at = now()")
    ids = [m.id for m in await chats.messages(user.id, thread.id, 500)]
    assert ids == sorted(ids)


async def test_list_is_capped_and_newest_first(chats, user, other, clock):
    clock.value = datetime(2026, 1, 1, tzinfo=UTC)
    threads = []
    for index in range(201):
        clock.value += timedelta(seconds=1)
        threads.append(await chats.create(user.id, f"t{index}"))
    clock.value += timedelta(seconds=1)
    await chats.append(user.id, threads[1].id, pair())
    listed = [c.title for c, _ in await chats.recent(user.id)]
    assert len(listed) == 200 and listed[:2] == ["t1", "t200"] and "t0" not in listed
    assert await chats.recent(other.id) == []


async def test_documents_keep_order_and_duplicates(chats, user):
    thread = await chats.create(user.id, "t")
    for name in ("b.pdf", "a.pdf", "b.pdf"):
        await chats.add_document(user.id, thread.id, DocumentIn(file_id=f"{user.id}/x", name=name, pages=1))
    _, documents = await chats.get(user.id, thread.id)
    assert [d.name for d in documents] == ["b.pdf", "a.pdf", "b.pdf"]
    assert [d.name for d in (await chats.recent(user.id))[0][1]] == ["b.pdf", "a.pdf", "b.pdf"]


async def test_other_owners_see_nothing(chats, user, other):
    thread = await chats.create(user.id, "t")
    await missing(chats.get(other.id, thread.id))
    await missing(chats.messages(other.id, thread.id, 10))
    await missing(chats.rename(other.id, thread.id, "x"))
    await missing(chats.append(other.id, thread.id, pair()))
    await missing(chats.add_document(other.id, thread.id, DocumentIn(file_id="f", name="n")))
    await missing(chats.delete(other.id, thread.id))
    assert (await chats.get(user.id, thread.id))[0].title == "t"
    await missing(chats.create("0" * 24, "t"))


async def test_delete_removes_only_its_children(chats, user, sql):
    keep, drop = await chats.create(user.id, "keep"), await chats.create(user.id, "drop")
    for thread in (keep, drop):
        await chats.append(user.id, thread.id, pair())
        await chats.add_document(user.id, thread.id, DocumentIn(file_id="f", name="n"))
    await chats.delete(user.id, drop.id)
    await missing(chats.delete(user.id, drop.id))
    assert await sql("SELECT DISTINCT conversation_id FROM chat.messages") == [(keep.id,)]
    assert await sql("SELECT conversation_id FROM chat.documents") == [(keep.id,)]


async def test_database_refuses_a_cross_owner_child(chats, user, other, sql):
    thread = await chats.create(user.id, "t")
    with pytest.raises(IntegrityError):
        await sql(
            "INSERT INTO chat.messages (id, user_id, conversation_id, role, content, created_at) "
            "VALUES (:id, :owner, :thread, 'user', 'x', now())",
            id="1" * 24,
            owner=other.id,
            thread=thread.id,
        )


async def test_nul_characters_are_removed(chats, user):
    thread = await chats.create(user.id, "New Chat")
    message = MessageIn(role="user", content="a\x00b", images=["x\x00y"])
    await chats.append(user.id, thread.id, [message])
    row = (await chats.messages(user.id, thread.id, 1))[0]
    assert (row.content, row.images) == ("ab", ["xy"])

"""C1-C5 behind the gateway and H1-H5 for the agent."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from askora.shared.errors import bad_request
from askora.shared.http import json_body
from askora.shared.trust import TrustedUser

from .schemas import AppendIn, DocumentIn, TitleIn, conversation_json, message_json
from .service import (
    new_title,
    recent_limit,
    renamed_title,
    require_id,
    require_owned_file,
    validate_batch,
)
from .store import HISTORY_LIMIT, ChatStore

public = APIRouter(prefix="/conversations")
private = APIRouter(prefix="/internal")
TITLE_LIMIT = 4 * 1024


def _store(request: Request) -> ChatStore:
    return request.app.state.store


Store = Annotated[ChatStore, Depends(_store)]


@public.get("")
async def list_conversations(user_id: TrustedUser, store: Store):
    return [conversation_json(c, docs) for c, docs in await store.recent(user_id)]


@public.post("", status_code=201)
async def create_conversation(
    user_id: TrustedUser,
    store: Store,
    body: Annotated[TitleIn, Depends(json_body(TitleIn, TITLE_LIMIT, allow_empty=True))],
):
    return conversation_json(await store.create(user_id, new_title(body.title)), [])


@public.patch("/{conversation_id}")
async def rename_conversation(
    conversation_id: str,
    user_id: TrustedUser,
    store: Store,
    body: Annotated[TitleIn, Depends(json_body(TitleIn, TITLE_LIMIT))],
):
    require_id(conversation_id)
    return conversation_json(*await store.rename(user_id, conversation_id, renamed_title(body.title)))


@public.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, user_id: TrustedUser, store: Store, request: Request):
    await store.delete(user_id, require_id(conversation_id))
    await request.app.state.cleaner.clean(user_id, conversation_id)
    return Response(status_code=204)


@public.get("/{conversation_id}/messages")
async def history(conversation_id: str, user_id: TrustedUser, store: Store):
    rows = await store.messages(user_id, require_id(conversation_id), HISTORY_LIMIT)
    return [message_json(m) for m in rows]


# The agent requests H1 with the trailing slash.
@private.get("/users/{user_id}/conversations/{conversation_id}/")
async def owned_conversation(user_id: str, conversation_id: str, store: Store):
    return conversation_json(*await store.get(user_id, require_id(conversation_id)))


@private.get("/users/{user_id}/conversations/{conversation_id}/messages")
async def recent_messages(user_id: str, conversation_id: str, store: Store, request: Request):
    limit = recent_limit(request.query_params.get("limit"))
    rows = await store.messages(user_id, require_id(conversation_id), limit)
    return [message_json(m) for m in rows]


@private.post("/users/{user_id}/conversations/{conversation_id}/messages", status_code=201)
async def append_messages(
    user_id: str,
    conversation_id: str,
    store: Store,
    body: Annotated[AppendIn, Depends(json_body(AppendIn, 8 * 1024 * 1024))],
):
    require_id(conversation_id)
    validate_batch(user_id, body.messages)
    rows = await store.append(user_id, conversation_id, body.messages)
    return JSONResponse([message_json(m) for m in rows], status_code=201)


@private.post("/users/{user_id}/conversations/{conversation_id}/documents", status_code=201)
async def register_document(
    user_id: str,
    conversation_id: str,
    store: Store,
    body: Annotated[DocumentIn, Depends(json_body(DocumentIn, 16 * 1024))],
):
    require_id(conversation_id)
    if not body.name:
        raise bad_request("A document name is required.")
    require_owned_file(user_id, body.file_id)
    await store.add_document(user_id, conversation_id, body)
    return {"ok": True}


@private.get("/keepalive")
async def keepalive(store: Store, request: Request):
    # "mongodb" is the legacy name for the primary database; it is PostgreSQL now.
    await store.ping()
    # A cloud instance sleeps between requests, so the daily call also retries cleanups.
    await request.app.state.cleaner.retry()
    return {"mongodb": "ok"}

"""Wire models. Input models accept server-owned fields only to discard them."""

from datetime import datetime
from typing import Any

from pydantic import Field, StrictInt, StrictStr

from askora.shared.http import WireModel, WireTime

from .models import Conversation, Document, Message


class TitleIn(WireModel):
    title: StrictStr = ""


class DocumentIn(WireModel):
    file_id: StrictStr = ""
    name: StrictStr = ""
    pages: StrictInt = Field(default=0, ge=-(2**31), lt=2**31)
    chunks: StrictInt = Field(default=0, ge=-(2**31), lt=2**31)
    created_at: datetime | None = None


class ArtifactFile(WireModel):
    name: StrictStr = ""
    content: StrictStr = ""


class Artifact(WireModel):
    id: StrictStr = ""
    type: StrictStr = ""
    title: StrictStr = ""
    files: list[ArtifactFile] = []
    created_at: WireTime | None = None


class Attachment(WireModel):
    file_id: StrictStr = ""
    name: StrictStr = ""
    mime: StrictStr = ""
    kind: StrictStr = ""


class Source(WireModel):
    title: StrictStr = ""
    url: StrictStr = ""


class MessageIn(WireModel):
    id: StrictStr = Field(default="", alias="_id")
    conversation_id: StrictStr = ""
    created_at: datetime | None = None
    role: StrictStr = ""
    content: StrictStr = ""
    agent: StrictStr = ""
    artifacts: list[Artifact] = []
    attachments: list[Attachment] = []
    images: list[StrictStr] = []
    sources: list[Source] = []


class AppendIn(WireModel):
    messages: list[MessageIn] = []


class DocumentOut(WireModel):
    file_id: str
    name: str
    pages: int
    chunks: int
    created_at: WireTime


class ConversationOut(WireModel):
    id: str = Field(alias="_id")
    user_id: str
    title: str
    documents: list[DocumentOut]
    created_at: WireTime
    updated_at: WireTime


class MessageOut(WireModel):
    id: str = Field(alias="_id")
    conversation_id: str
    role: str
    content: str
    agent: str | None = None
    artifacts: list[Any]
    attachments: list[Any]
    images: list[Any]
    sources: list[Any]
    created_at: WireTime


def conversation_json(conversation: Conversation, documents: list[Document]) -> dict:
    return ConversationOut(
        id=conversation.id,
        user_id=conversation.user_id,
        title=conversation.title,
        documents=[
            DocumentOut(
                file_id=d.file_id, name=d.name, pages=d.pages, chunks=d.chunks, created_at=d.created_at
            )
            for d in documents
        ],
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    ).wire()


def message_json(message: Message) -> dict:
    out = MessageOut(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,
        content=message.content,
        agent=message.agent,
        artifacts=message.artifacts,
        attachments=message.attachments,
        images=message.images,
        sources=message.sources,
        created_at=message.created_at,
    ).wire()
    if not out["agent"]:
        del out["agent"]
    return out

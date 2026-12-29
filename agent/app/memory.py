"""Recent plain-text turns, cached in Redis and rebuilt from the chat service."""

import json

from redis.asyncio import Redis

from .clients import ChatClient

MAX_MESSAGES = 20
MAX_CHARS = 6000
TTL_SECONDS = 24 * 3600
Turn = dict[str, str]


def _key(conversation_id: str) -> str:
    return f"memory:{conversation_id}"


def _encode(role: str, content: str) -> str:
    return json.dumps({"role": role, "content": content[:MAX_CHARS]}, ensure_ascii=False)


class Memory:
    def __init__(self, redis: Redis, chat: ChatClient):
        self._redis = redis
        self._chat = chat

    async def load(self, user_id: str, conversation_id: str) -> list[Turn]:
        cached = await self._redis.lrange(_key(conversation_id), 0, -1)
        if cached:
            return [json.loads(item) for item in cached]
        messages = await self._chat.recent(user_id, conversation_id, MAX_MESSAGES)
        turns = [_encode(m["role"], m["content"]) for m in messages]
        if turns:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.delete(_key(conversation_id))
                pipe.rpush(_key(conversation_id), *turns)
                pipe.expire(_key(conversation_id), TTL_SECONDS)
                await pipe.execute()
        return [json.loads(turn) for turn in turns]

    async def append(self, conversation_id: str, prompt: str, answer: str) -> None:
        """RPUSHX leaves a cold cache cold, so it never holds only the newest pair."""
        key = _key(conversation_id)
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.rpushx(key, _encode("user", prompt))
            pipe.rpushx(key, _encode("assistant", answer))
            pipe.ltrim(key, -MAX_MESSAGES, -1)
            pipe.expire(key, TTL_SECONDS)
            await pipe.execute()

    async def forget(self, conversation_id: str) -> None:
        await self._redis.delete(_key(conversation_id))

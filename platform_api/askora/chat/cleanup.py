"""Removal of vectors, files and cached text after a thread is deleted, retried until it works."""

import asyncio
import logging

from askora.shared.clients import ServiceClient
from askora.shared.errors import ApiError

from .store import ChatStore

log = logging.getLogger("askora.chat.cleanup")
CLEANUP_TIMEOUT_SECONDS = 10
RETRY_SECONDS = 15 * 60
RETRY_BATCH = 20


class AssetCleaner:
    def __init__(self, agent: ServiceClient | None, store: ChatStore):
        self._agent = agent
        self._store = store

    async def clean(self, user_id: str, conversation_id: str) -> None:
        if self._agent is None:
            return
        path = f"/internal/users/{user_id}/conversations/{conversation_id}"
        try:
            await self._agent.call("DELETE", path, timeout=CLEANUP_TIMEOUT_SECONDS)
        except ApiError as exc:
            # The thread is already gone. Its pending row stays, so this is tried again.
            log.warning(
                "asset cleanup failed",
                extra={"fields": {"conversation_id": conversation_id, "code": exc.code}},
            )
            return
        await self._store.cleanup_done(conversation_id)

    async def retry(self) -> None:
        waiting = await self._store.pending_cleanups(RETRY_BATCH)
        await asyncio.gather(*(self.clean(user_id, thread) for user_id, thread in waiting))

    async def retry_forever(self) -> None:
        while True:
            await asyncio.sleep(RETRY_SECONDS)
            try:
                await self.retry()
            except Exception:
                log.exception("cleanup retry failed")

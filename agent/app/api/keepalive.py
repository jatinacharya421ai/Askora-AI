"""O2: a daily touch that stops free-tier stores from going idle."""

import asyncio
import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .deps import DepsDep

router = APIRouter()
log = logging.getLogger("app.keepalive")
CHECK_TIMEOUT_SECONDS = 30


@router.post("/internal/keepalive")
async def keepalive(request: Request, deps: DepsDep):
    # "mongodb" is the legacy key for the primary database, now PostgreSQL.
    checks = {
        "vectors": deps.index.ping(),
        "redis": request.app.state.redis.ping(),
        "mongodb": deps.chat.ping(),
    }

    async def run(name: str, check) -> str:
        try:
            async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
                await check
            return "ok"
        except Exception as exc:
            log.error("keepalive check failed: %s %s", name, type(exc).__name__)
            return "error"

    outcomes = await asyncio.gather(*(run(name, check) for name, check in checks.items()))
    result = dict(zip(checks, outcomes, strict=True))
    healthy = all(outcome == "ok" for outcome in outcomes)
    return JSONResponse(result, status_code=200 if healthy else 503)

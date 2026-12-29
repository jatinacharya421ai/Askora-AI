"""D1 private downloads and D2 cleanup after a conversation is deleted."""

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse

from ..errors import not_found
from ..uploads import owned_key
from .deps import DepsDep, UserId

router = APIRouter()


@router.get("/files/{key:path}")
async def download(key: str, deps: DepsDep, user_id: UserId):
    response = await deps.storage.response(key) if owned_key(user_id, key) else None
    if response is None:
        return JSONResponse({"code": "not_found", "message": "File not found."}, status_code=404)
    return response


@router.delete("/internal/users/{user_id}/conversations/{conversation_id}", status_code=204)
async def delete_assets(user_id: str, conversation_id: str, deps: DepsDep):
    if not owned_key(user_id, f"{user_id}/{conversation_id}/x"):
        raise not_found()
    await deps.index.delete(user_id, conversation_id)
    await deps.storage.delete_prefix(f"{user_id}/{conversation_id}/")
    await deps.memory.forget(conversation_id)
    return Response(status_code=204)

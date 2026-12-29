from typing import Annotated

from fastapi import Depends, Header, Request

from ..errors import AgentError
from ..graph.context import Deps


def _deps(request: Request) -> Deps:
    return request.app.state.deps


async def _user(x_user_id: Annotated[str, Header()] = "") -> str:
    if not x_user_id:
        raise AgentError(401, "unauthorized", "Sign in required", "Please sign in.")
    return x_user_id


DepsDep = Annotated[Deps, Depends(_deps)]
UserId = Annotated[str, Depends(_user)]

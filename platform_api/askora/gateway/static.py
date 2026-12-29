"""Optional single-page-app hosting, used when the gateway serves the site itself."""

from pathlib import Path

from fastapi import Response
from fastapi.responses import FileResponse

from askora.shared.errors import not_found


class StaticSite:
    def __init__(self, directory: str):
        self._root = Path(directory).resolve()
        self._index = self._root / "index.html"

    def response(self, path: str) -> Response:
        candidate = self._resolve(path)
        if candidate is None or candidate == self._index:
            if not self._index.is_file():
                raise not_found()
            return FileResponse(self._index, headers={"Cache-Control": "no-cache"})
        hashed = candidate.is_relative_to(self._root / "assets")
        policy = "public, max-age=31536000, immutable" if hashed else "public, max-age=3600"
        return FileResponse(candidate, headers={"Cache-Control": policy})

    def _resolve(self, path: str) -> Path | None:
        try:
            candidate = (self._root / path.lstrip("/")).resolve()
            inside = candidate.is_relative_to(self._root) and candidate.is_file()
        except (OSError, ValueError):
            return None
        return candidate if inside else None

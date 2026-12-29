"""Private file storage: a local volume, an S3-compatible bucket or GCS."""

import asyncio
import shutil
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx
from fastapi import Response
from fastapi.responses import FileResponse, RedirectResponse
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse

from .config import Settings
from .gcp import MetadataTokens
from .uploads import INLINE_TYPES, display_name

SIGNED_URL_SECONDS = 300
FILE_POLICY = "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"


class Storage(Protocol):
    async def put(self, key: str, data: bytes, mime: str) -> None: ...

    async def response(self, key: str) -> Response | None:
        """A download response, or None if the object does not exist."""

    async def delete_prefix(self, prefix: str) -> None: ...


def file_headers(key: str, mime: str) -> dict[str, str]:
    disposition = "inline" if mime in INLINE_TYPES else "attachment"
    return {
        "Content-Disposition": f'{disposition}; filename="{display_name(key)}"',
        "Content-Security-Policy": FILE_POLICY,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }


class LocalStorage:
    """Files under one root, each with a .meta sidecar holding its MIME type."""

    def __init__(self, root: Path):
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if path == self._root or not path.is_relative_to(self._root):
            raise ValueError("key escapes the storage root")
        return path

    async def put(self, key: str, data: bytes, mime: str) -> None:
        def write() -> None:
            path = self._path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            _sidecar(path).write_text(mime, encoding="ascii")

        await asyncio.to_thread(write)

    async def response(self, key: str) -> Response | None:
        def mime_of(path: Path) -> str | None:
            return _sidecar(path).read_text("ascii") if path.is_file() and _sidecar(path).is_file() else None

        try:
            path = self._path(key)
            mime = await asyncio.to_thread(mime_of, path)
        except (OSError, ValueError):
            return None
        return FileResponse(path, media_type=mime, headers=file_headers(key, mime)) if mime else None

    async def delete_prefix(self, prefix: str) -> None:
        path = self._path(prefix)
        if await asyncio.to_thread(path.is_dir):
            await asyncio.to_thread(shutil.rmtree, path)


def _sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".meta")


class S3Storage:
    def __init__(self, client, bucket: str):
        self._client = client
        self._bucket = bucket

    async def put(self, key: str, data: bytes, mime: str) -> None:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=mime,
            ContentDisposition=file_headers(key, mime)["Content-Disposition"],
        )

    async def response(self, key: str) -> Response | None:
        from botocore.exceptions import ClientError

        try:
            await asyncio.to_thread(self._client.head_object, Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return None
            raise
        url = await asyncio.to_thread(
            self._client.generate_presigned_url,
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=SIGNED_URL_SECONDS,
        )
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store"})

    async def delete_prefix(self, prefix: str) -> None:
        def delete() -> None:
            pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket, Prefix=prefix)
            for page in pages:
                keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
                if keys:
                    self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": keys, "Quiet": True})

        await asyncio.to_thread(delete)


class GcsStorage:
    API = "https://storage.googleapis.com"

    def __init__(self, bucket: str, http: httpx.AsyncClient, tokens: MetadataTokens):
        self._http = http
        self._tokens = tokens
        self._objects = f"{self.API}/storage/v1/b/{quote(bucket, safe='')}/o"
        self._uploads = f"{self.API}/upload/storage/v1/b/{quote(bucket, safe='')}/o"

    async def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {await self._tokens.access_token()}"}

    async def put(self, key: str, data: bytes, mime: str) -> None:
        response = await self._http.post(
            self._uploads,
            params={"uploadType": "media", "name": key},
            content=data,
            headers={**await self._headers(), "Content-Type": mime},
            timeout=60,
        )
        response.raise_for_status()

    async def response(self, key: str) -> Response | None:
        url = f"{self._objects}/{quote(key, safe='')}"
        metadata = await self._http.get(url, headers=await self._headers())
        if metadata.status_code == 404:
            return None
        metadata.raise_for_status()
        mime = metadata.json().get("contentType", "application/octet-stream")
        request = self._http.build_request("GET", url, params={"alt": "media"}, headers=await self._headers())
        media = await self._http.send(request, stream=True)
        if media.status_code != 200:
            await media.aclose()
            return None
        return StreamingResponse(
            media.aiter_bytes(),
            media_type=mime,
            headers=file_headers(key, mime),
            background=BackgroundTask(media.aclose),
        )

    async def delete_prefix(self, prefix: str) -> None:
        params = {"prefix": prefix}
        while True:
            page = await self._http.get(self._objects, params=params, headers=await self._headers())
            page.raise_for_status()
            body = page.json()
            for item in body.get("items", []):
                url = f"{self._objects}/{quote(item['name'], safe='')}"
                deleted = await self._http.delete(url, headers=await self._headers())
                if deleted.status_code != 404:
                    deleted.raise_for_status()
            if not body.get("nextPageToken"):
                return
            params["pageToken"] = body["nextPageToken"]


def build_storage(settings: Settings, http: httpx.AsyncClient, tokens: MetadataTokens) -> Storage:
    if settings.storage_backend == "gcs":
        return GcsStorage(settings.gcs_bucket, http, tokens)
    if settings.storage_backend == "s3":
        import boto3

        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url or None,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id or None,
            aws_secret_access_key=settings.s3_secret_access_key or None,
        )
        return S3Storage(client, settings.s3_bucket)
    return LocalStorage(settings.storage_dir)

import json
import time

import httpx
import pytest
from botocore.exceptions import ClientError

from app.gcp import MetadataTokens
from app.storage import GcsStorage, LocalStorage, S3Storage

KEY = f"{'a' * 24}/{'c' * 24}/0123456789ab-report.pdf"
PREFIX = KEY.rsplit("/", 1)[0] + "/"


async def test_local_roundtrip_and_containment(tmp_path):
    storage = LocalStorage(tmp_path / "files")
    await storage.put(KEY, b"data", "application/pdf")
    other = KEY.replace("c" * 24, "d" * 24)
    await storage.put(other, b"keep", "application/zip")
    response = await storage.response(KEY)
    assert response.media_type == "application/pdf"
    assert response.headers["content-disposition"] == 'inline; filename="report.pdf"'
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert (await storage.response(other)).headers["content-disposition"].startswith("attachment")
    (tmp_path / "outside").write_text("secret")
    for bad in ("../outside", KEY + "x", KEY + ".meta", PREFIX):
        assert await storage.response(bad) is None
    with pytest.raises(ValueError):
        await storage.put("../../evil", b"", "x")
    with pytest.raises(ValueError):
        await storage.delete_prefix("")
    await storage.delete_prefix(PREFIX)
    await storage.delete_prefix(PREFIX)
    assert await storage.response(KEY) is None and await storage.response(other) is not None


class FakeS3:
    def __init__(self):
        self.objects, self.deleted = {}, []

    def put_object(self, **kwargs):
        self.objects[kwargs["Key"]] = kwargs

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        return f"https://s3/{Params['Key']}?expires={ExpiresIn}"

    def get_paginator(self, name):
        keys = list(self.objects)

        class Pages:
            def paginate(self, Bucket, Prefix):
                matching = [{"Key": k} for k in keys if k.startswith(Prefix)]
                yield {"Contents": matching[:1]}
                yield {"Contents": matching[1:]}
                yield {}

        return Pages()

    def delete_objects(self, Bucket, Delete):
        self.deleted += [o["Key"] for o in Delete["Objects"]]


async def test_s3_redirects_and_deletes_every_page():
    client = FakeS3()
    storage = S3Storage(client, "bucket")
    for name in ("a", "b", "c"):
        await storage.put(PREFIX + name, b"x", "image/png")
    await storage.put("other/x/y", b"x", "image/png")
    response = await storage.response(PREFIX + "a")
    assert response.status_code == 302 and response.headers["location"].endswith("expires=300")
    assert client.objects[PREFIX + "a"]["ContentType"] == "image/png"
    assert await storage.response("missing") is None
    await storage.delete_prefix(PREFIX)
    assert client.deleted == [PREFIX + n for n in "abc"]


def fake_gcs(objects, tokens_issued):
    async def handler(request):
        if request.url.host == "metadata.google.internal":
            assert request.headers["metadata-flavor"] == "Google"
            tokens_issued.append(request.url.path)
            return httpx.Response(200, json={"access_token": "oauth", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer oauth"
        if request.method == "POST":
            objects[request.url.params["name"]] = (await request.aread(), request.headers["content-type"])
            return httpx.Response(200, json={})
        name = request.url.raw_path.decode().split("?")[0].partition("/o/")[2].replace("%2F", "/")
        if not name:
            keys = sorted(k for k in objects if k.startswith(request.url.params["prefix"]))
            page = {"items": [{"name": k} for k in keys[:1]]}
            if len(keys) > 1:
                page["nextPageToken"] = "more"
            return httpx.Response(200, json=page)
        if name not in objects:
            return httpx.Response(404)
        if request.method == "DELETE":
            del objects[name]
            return httpx.Response(204)
        data, mime = objects[name]
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=data)
        return httpx.Response(200, json={"contentType": mime})

    return httpx.MockTransport(handler)


async def test_gcs_roundtrip():
    objects, issued = {}, []
    async with httpx.AsyncClient(transport=fake_gcs(objects, issued)) as http:
        storage = GcsStorage("bucket", http, MetadataTokens(http))
        await storage.put(KEY, b"data", "application/pdf")
        await storage.put(PREFIX + "second", b"2", "image/png")
        response = await storage.response(KEY)
        assert b"".join([chunk async for chunk in response.body_iterator]) == b"data"
        assert response.headers["content-type"] == "application/pdf"
        assert await storage.response("missing") is None
        await storage.delete_prefix(PREFIX)
    assert objects == {} and len(issued) == 1


async def test_id_tokens_are_cached_per_audience_until_near_expiry():
    import base64

    lifetime = [3600]
    audiences = []

    def handler(request):
        audiences.append(request.url.params["audience"])
        claims = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + lifetime[0]}).encode())
        return httpx.Response(200, text=f"h.{claims.decode().rstrip('=')}.s")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tokens = MetadataTokens(http)
        for _ in range(2):
            await tokens.id_token("https://a")
        lifetime[0] = 200  # inside the five-minute refresh margin
        for _ in range(2):
            await tokens.id_token("https://b")
    assert audiences == ["https://a", "https://b", "https://b"]

"""Where routes and photos live.

Routes are stored as one JSON document per share code in Supabase Storage
(bucket `route-data`, private). Photos go to a public bucket (`route-photos`).
Why JSON files and not tables: the Supabase secret key can't create tables
(no SQL access), and a route is always read/written as a whole, so a document
per route is simpler and needs zero setup. See docs/FEATURE_LOG.md (F-02).

LocalStore keeps the same data in ./data — used for tests and offline demos.
"""
import json
from pathlib import Path
from typing import Optional

import httpx

from . import config


class StorageError(RuntimeError):
    pass


class LocalStore:
    name = "local"

    def __init__(self, root: Path):
        self.root = root
        (root / "routes").mkdir(parents=True, exist_ok=True)
        (root / "photos").mkdir(parents=True, exist_ok=True)

    async def setup(self):
        return None

    async def get_doc(self, path: str) -> Optional[dict]:
        p = self.root / f"{path}.json"
        return json.loads(p.read_text("utf-8")) if p.exists() else None

    async def save_doc(self, path: str, doc: dict) -> None:
        p = self.root / f"{path}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), "utf-8")

    async def get_route(self, code: str) -> Optional[dict]:
        return await self.get_doc(f"routes/{code}")

    async def save_route(self, route: dict) -> None:
        await self.save_doc(f"routes/{route['code']}", route)

    async def upload_photo(self, path: str, data: bytes, content_type: str) -> str:
        p = self.root / "photos" / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return f"/media/photos/{path}"


class SupabaseStore:
    name = "supabase"

    def __init__(self, url: str, key: str, data_bucket: str, photo_bucket: str):
        self.url = url
        self.data_bucket = data_bucket
        self.photo_bucket = photo_bucket
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        self.client = httpx.AsyncClient(timeout=20, headers=self.headers)

    async def setup(self):
        """Create the two buckets if they don't exist yet (idempotent)."""
        r = await self.client.get(f"{self.url}/storage/v1/bucket")
        if r.status_code != 200:
            raise StorageError(f"Supabase bucket list failed: {r.status_code} {r.text[:200]}")
        existing = {b["id"] for b in r.json()}
        for bucket, public in ((self.data_bucket, False), (self.photo_bucket, True)):
            if bucket not in existing:
                c = await self.client.post(f"{self.url}/storage/v1/bucket",
                                           json={"id": bucket, "name": bucket, "public": public})
                if c.status_code not in (200, 201) and "already exists" not in c.text:
                    raise StorageError(f"Could not create bucket {bucket}: {c.status_code} {c.text[:200]}")

    async def get_doc(self, path: str) -> Optional[dict]:
        try:
            r = await self.client.get(f"{self.url}/storage/v1/object/{self.data_bucket}/{path}.json",
                                      headers={"Cache-Control": "no-cache"})
        except httpx.HTTPError as e:
            raise StorageError(f"Supabase unreachable: {type(e).__name__}")
        if r.status_code == 200:
            return r.json()
        if r.status_code in (400, 404):
            return None
        raise StorageError(f"Supabase read failed: {r.status_code} {r.text[:200]}")

    async def save_doc(self, path: str, doc: dict) -> None:
        body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        try:
            r = await self.client.post(
                f"{self.url}/storage/v1/object/{self.data_bucket}/{path}.json",
                content=body,
                headers={"Content-Type": "application/json", "x-upsert": "true", "Cache-Control": "no-cache"},
            )
        except httpx.HTTPError as e:
            raise StorageError(f"Supabase unreachable: {type(e).__name__}")
        if r.status_code not in (200, 201):
            raise StorageError(f"Supabase save failed: {r.status_code} {r.text[:200]}")

    async def get_route(self, code: str) -> Optional[dict]:
        return await self.get_doc(f"routes/{code}")

    async def save_route(self, route: dict) -> None:
        await self.save_doc(f"routes/{route['code']}", route)

    async def upload_photo(self, path: str, data: bytes, content_type: str) -> str:
        r = await self.client.post(
            f"{self.url}/storage/v1/object/{self.photo_bucket}/{path}",
            content=data,
            headers={"Content-Type": content_type or "image/jpeg", "x-upsert": "true"},
        )
        if r.status_code not in (200, 201):
            raise StorageError(f"Photo upload failed: {r.status_code} {r.text[:200]}")
        return f"{self.url}/storage/v1/object/public/{self.photo_bucket}/{path}"


def make_store():
    if config.STORAGE_BACKEND == "supabase":
        return SupabaseStore(config.SUPABASE_URL, config.SUPABASE_SERVICE_KEY,
                             config.SUPABASE_DATA_BUCKET, config.SUPABASE_PHOTO_BUCKET)
    return LocalStore(config.LOCAL_DATA_DIR)

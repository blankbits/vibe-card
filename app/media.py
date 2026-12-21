from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional, Protocol, Tuple

from app.config import Settings

SAFE_KEY_RE = re.compile(r"^[a-zA-Z0-9._/-]+$")


def validate_blob_key(blob_key: str) -> str:
    cleaned = blob_key.strip().lstrip("/")
    if not cleaned or ".." in cleaned or not SAFE_KEY_RE.match(cleaned):
        raise ValueError("Invalid media key")
    return cleaned


class MediaStore(Protocol):
    def save(self, blob_key: str, data: bytes, content_type: str) -> str: ...
    def get_metadata(self, blob_key: str) -> Optional[Tuple[int, str]]: ...
    def read_range(self, blob_key: str, start: int, end: int) -> bytes: ...
    def delete(self, blob_key: str) -> None: ...


class LocalMediaStore:
    def __init__(self, root: Path) -> None:
        self._root = root / "media"
        self._root.mkdir(parents=True, exist_ok=True)

    def _paths(self, blob_key: str) -> Tuple[Path, Path]:
        key = validate_blob_key(blob_key)
        data_path = (self._root / key).resolve()
        if not str(data_path).startswith(str(self._root.resolve())):
            raise ValueError("Invalid media path")
        meta_path = data_path.with_name(data_path.name + ".meta.json")
        return data_path, meta_path

    def save(self, blob_key: str, data: bytes, content_type: str) -> str:
        key = validate_blob_key(blob_key)
        data_path, meta_path = self._paths(key)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_bytes(data)
        meta_path.write_text(json.dumps({"content_type": content_type, "size": len(data)}))
        return key

    def get_metadata(self, blob_key: str) -> Optional[Tuple[int, str]]:
        try:
            data_path, meta_path = self._paths(blob_key)
        except ValueError:
            return None
        if not data_path.exists():
            return None
        content_type = "application/octet-stream"
        if meta_path.exists():
            try:
                content_type = json.loads(meta_path.read_text()).get("content_type") or content_type
            except (OSError, ValueError):
                pass
        return data_path.stat().st_size, content_type

    def read_range(self, blob_key: str, start: int, end: int) -> bytes:
        data_path, _ = self._paths(blob_key)
        with data_path.open("rb") as f:
            f.seek(start)
            return f.read(end - start + 1)

    def delete(self, blob_key: str) -> None:
        try:
            data_path, meta_path = self._paths(blob_key)
        except ValueError:
            return
        data_path.unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)


class GCSMediaStore:
    def __init__(self, project: str, bucket_name: str) -> None:
        from google.cloud import storage

        if not bucket_name:
            raise RuntimeError("GCS_BUCKET must be configured when STORAGE_BACKEND=gcp")
        self._client = storage.Client(project=project)
        self._bucket = self._client.bucket(bucket_name)

    def save(self, blob_key: str, data: bytes, content_type: str) -> str:
        key = validate_blob_key(blob_key)
        blob = self._bucket.blob(key)
        blob.cache_control = "private, max-age=3600"
        blob.upload_from_string(data, content_type=content_type)
        return key

    def get_metadata(self, blob_key: str) -> Optional[Tuple[int, str]]:
        from google.api_core.exceptions import NotFound

        try:
            key = validate_blob_key(blob_key)
        except ValueError:
            return None
        blob = self._bucket.blob(key)
        try:
            blob.reload()
        except NotFound:
            return None
        if blob.size is None:
            return None
        return int(blob.size), blob.content_type or "application/octet-stream"

    def read_range(self, blob_key: str, start: int, end: int) -> bytes:
        key = validate_blob_key(blob_key)
        blob = self._bucket.blob(key)
        return blob.download_as_bytes(start=start, end=end)

    def delete(self, blob_key: str) -> None:
        from google.api_core.exceptions import NotFound

        try:
            key = validate_blob_key(blob_key)
        except ValueError:
            return
        try:
            self._bucket.blob(key).delete()
        except NotFound:
            pass


def build_media_store(settings: Settings) -> MediaStore:
    if settings.storage_backend == "gcp":
        return GCSMediaStore(project=settings.gcp_project, bucket_name=settings.gcs_bucket)
    return LocalMediaStore(settings.local_data_dir)

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    storage_backend: str
    gcp_project: str
    firestore_database: str
    gcs_bucket: str
    admin_password: str
    session_secret: str
    local_data_dir: Path
    is_cloud_run: bool
    max_photo_bytes: int = 10 * 1024 * 1024  # 10 MiB
    max_video_bytes: int = 28 * 1024 * 1024  # 28 MiB (under Cloud Run 32 MiB HTTP/1.1 limit)
    stream_chunk_bytes: int = 2 * 1024 * 1024  # 2 MiB per HTTP 206 video range chunk


def load_settings() -> Settings:
    is_cloud_run = bool(os.environ.get("K_SERVICE"))
    gcs_bucket = os.environ.get("GCS_BUCKET", "").strip()
    default_backend = "gcp" if (is_cloud_run or gcs_bucket) else "local"
    storage_backend = os.environ.get("STORAGE_BACKEND", default_backend).strip().lower()

    admin_password = os.environ.get("ADMIN_PASSWORD", "").strip()
    if not admin_password and not is_cloud_run:
        admin_password = "holiday-dev-password"

    session_secret = os.environ.get("SESSION_SECRET", "").strip()
    if not session_secret:
        session_secret = secrets.token_urlsafe(32)

    local_dir = Path(os.environ.get("LOCAL_DATA_DIR", "local_data")).resolve()
    return Settings(
        storage_backend=storage_backend,
        gcp_project=os.environ.get("GCP_PROJECT")
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or "blankbits",
        firestore_database=os.environ.get("FIRESTORE_DATABASE", "(default)").strip()
        or "(default)",
        gcs_bucket=gcs_bucket,
        admin_password=admin_password,
        session_secret=session_secret,
        local_data_dir=local_dir,
        is_cloud_run=is_cloud_run,
    )

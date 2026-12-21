from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


THEMES: dict[str, dict[str, str]] = {
    "evergreen": {
        "label": "Evergreen & Champagne Gold",
        "description": "Deep forest pine envelope, brushed gold wax seal, warm cotton paper.",
    },
    "crimson": {
        "label": "Crimson & Ivory",
        "description": "Rich burgundy stationery, embossed gold accents, warm linen card.",
    },
    "winter-sky": {
        "label": "Winter Twilight",
        "description": "Deep slate-blue envelope, brushed silver-gold seal, crisp snow paper.",
    },
}

DEFAULT_THEME = "evergreen"
DEFAULT_DEMO_PHOTO_URL = "/static/img/demo-holiday.jpg"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned[:48] or "holiday-card"


def safe_external_url(url: str | None) -> str | None:
    if not url:
        return None
    trimmed = url.strip()
    if trimmed.startswith(("https://", "http://")):
        return trimmed
    return None


class Card(BaseModel):
    slug: str
    title: str
    subtitle: str = "WINTER 2026"
    message: str
    signature: str = "With love,"
    sender_name: str = "The Blankbits Family"
    theme: str = DEFAULT_THEME
    photo_key: Optional[str] = None
    photo_url: Optional[str] = DEFAULT_DEMO_PHOTO_URL
    video_key: Optional[str] = None
    video_external_url: Optional[str] = None
    comments_enabled: bool = True
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)

    def resolved_photo_src(self) -> str:
        if self.photo_key:
            return f"/media/{self.photo_key}"
        return self.photo_url or DEFAULT_DEMO_PHOTO_URL

    def resolved_video_src(self) -> Optional[str]:
        if self.video_key:
            return f"/media/{self.video_key}"
        return safe_external_url(self.video_external_url)

    def has_video(self) -> bool:
        return bool(self.resolved_video_src())


class Recipient(BaseModel):
    id: str
    card_slug: str
    name: str
    email: str = ""
    token: str
    created_at: str = Field(default_factory=utc_now_iso)
    first_opened_at: Optional[str] = None
    last_opened_at: Optional[str] = None
    open_count: int = 0
    video_watched_at: Optional[str] = None
    video_watch_count: int = 0


class Comment(BaseModel):
    id: str
    card_slug: str
    recipient_id: Optional[str] = None
    author_name: str
    body: str
    created_at: str = Field(default_factory=utc_now_iso)


class ReceiptPayload(BaseModel):
    token: str
    event: Literal["opened", "video_watched"] = "opened"

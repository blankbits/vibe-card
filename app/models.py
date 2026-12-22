from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


THEMES: dict[str, dict[str, object]] = {
    "evergreen": {
        "label": "Evergreen & Champagne Gold",
        "description": "Deep forest pine envelope, brushed gold wax seal, warm cotton paper.",
        "swatches": {
            "bg": "linear-gradient(135deg, #0f2019, #1b362a)",
            "envelope": "#1f3c30",
            "seal": "radial-gradient(circle at 32% 28%, #d7b774, #a9833d 62%, #765822)",
            "paper": "#fbf8f1",
        },
    },
    "crimson": {
        "label": "Crimson & Ivory",
        "description": "Rich burgundy stationery, embossed gold accents, warm linen card.",
        "swatches": {
            "bg": "linear-gradient(135deg, #2c0f15, #471822)",
            "envelope": "#551d29",
            "seal": "radial-gradient(circle at 32% 28%, #dfbf7f, #ae8740 64%, #7a5b24)",
            "paper": "#fdfaf3",
        },
    },
    "winter-sky": {
        "label": "Winter Twilight",
        "description": "Deep slate-blue envelope, brushed silver-gold seal, crisp snow paper.",
        "swatches": {
            "bg": "linear-gradient(135deg, #101b29, #1d3147)",
            "envelope": "#233a54",
            "seal": "radial-gradient(circle at 32% 28%, #dec288, #aa8948 64%, #735a29)",
            "paper": "#faf9f5",
        },
    },
    "frost-blue": {
        "label": "Frost Blue & Champagne Gold",
        "description": "Medium-light winter blue backdrop, slate-blue envelope, brushed gold wax seal, ivory paper.",
        "swatches": {
            "bg": "linear-gradient(135deg, #5c8db5, #8cb4d4)",
            "envelope": "#47749b",
            "seal": "radial-gradient(circle at 32% 28%, #e4c786, #b79047 64%, #826227)",
            "paper": "#fcfaf6",
        },
    },
}

DEFAULT_THEME = "evergreen"
DEFAULT_DEMO_PHOTO_URL = "/static/img/demo-holiday.jpg"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


CARD_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def is_valid_card_name(value: str) -> bool:
    cleaned = value.strip()
    return 1 <= len(cleaned) <= 48 and bool(CARD_NAME_RE.match(cleaned))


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


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def parse_email_list(raw_text: str) -> List[str]:
    if not raw_text:
        return []
    tokens = re.split(r"[\s,;]+", raw_text.strip())
    result: List[str] = []
    seen: set[str] = set()
    for token in tokens:
        cleaned = token.strip().strip("<>\"'")
        if not cleaned or not EMAIL_RE.match(cleaned):
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def canonical_email_key(raw_email: str) -> str:
    emails = parse_email_list(raw_email)
    if emails:
        return ",".join(sorted(e.lower() for e in emails))
    return raw_email.strip().lower()


def strip_salutation_prefix(value: str) -> str:
    cleaned = re.sub(r"^(?:dear|to)\s+", "", value.strip(), flags=re.IGNORECASE)
    return cleaned.rstrip(",!:").strip()


class Card(BaseModel):
    slug: str
    title: str
    subtitle: str = "winter-2026"
    message: str
    signature: str = "With love,"
    sender_name: str = "The Blankbits Family"
    theme: str = DEFAULT_THEME
    photo_key: Optional[str] = None
    photo_url: Optional[str] = DEFAULT_DEMO_PHOTO_URL
    video_key: Optional[str] = None
    video_external_url: Optional[str] = None
    comments_enabled: bool = True
    allow_photo_download: bool = True
    intro_text: str = ""
    previous_slugs: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)

    def url_name(self) -> str:
        return self.subtitle if is_valid_card_name(self.subtitle) else self.slug

    def resolved_photo_src(self) -> str:
        if self.photo_key:
            return f"/media/{self.photo_key}"
        return self.photo_url or DEFAULT_DEMO_PHOTO_URL

    def photo_download_url(self) -> str:
        if self.photo_key:
            return f"/media/{self.photo_key}?download=1"
        return self.resolved_photo_src()

    def resolved_video_src(self) -> Optional[str]:
        if self.video_key:
            return f"/media/{self.video_key}"
        return safe_external_url(self.video_external_url)

    def has_video(self) -> bool:
        return bool(self.resolved_video_src())

    def resolved_intro_text(self) -> str:
        if self.intro_text.strip():
            return self.intro_text.strip()
        if self.has_video():
            return (
                f"A personal holiday card from {self.sender_name}. "
                "Open the wax-sealed envelope to read this year's note, "
                "watch a short video greeting, and sign the family & friends guestbook."
            )
        return (
            f"A personal holiday card from {self.sender_name}. "
            "Open the wax-sealed envelope to read this year's note and sign the family & friends guestbook."
        )


class Recipient(BaseModel):
    id: str
    card_slug: str
    name: str
    email: str = ""
    to_line: str = ""
    cc_emails: List[str] = Field(default_factory=list)
    token: str
    created_at: str = Field(default_factory=utc_now_iso)
    first_opened_at: Optional[str] = None
    last_opened_at: Optional[str] = None
    open_count: int = 0
    video_watched_at: Optional[str] = None
    video_watch_count: int = 0

    def email_list(self) -> List[str]:
        return parse_email_list(self.email)

    def formatted_emails(self) -> str:
        parsed = self.email_list()
        return ", ".join(parsed) if parsed else self.email.strip()

    def display_to(self) -> str:
        return (self.to_line or self.name).strip()

    def envelope_label(self) -> str:
        raw = self.display_to()
        cleaned = strip_salutation_prefix(raw)
        return cleaned or self.name

    def card_salutation(self) -> str:
        raw = self.display_to()
        if not raw:
            return ""
        lower = raw.lower()
        if lower.startswith(("dear ", "to ", "hi ", "hello ", "happy ", "merry ")):
            return raw if raw.endswith((",", "!", ":")) else f"{raw},"
        return f"Dear {raw},"

    def cc_csv(self) -> str:
        return ", ".join(self.cc_emails)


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

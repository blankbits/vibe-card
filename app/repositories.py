from __future__ import annotations

import json
import secrets
import threading
from pathlib import Path
from typing import Iterable, List, Optional, Protocol, Tuple, Union

from app.config import Settings
from app.models import (
    Card,
    Comment,
    Recipient,
    canonical_email_key,
    parse_email_list,
    utc_now_iso,
)

RecipientEntry = Union[
    Tuple[str, str],
    Tuple[str, str, str],
    Tuple[str, str, str, List[str]],
]


def _unpack_entry(entry: RecipientEntry) -> Tuple[str, str, str, List[str]]:
    if len(entry) == 4:
        name, email, to_line, cc_emails = entry
    elif len(entry) == 3:
        name, email, to_line = entry
        cc_emails = []
    else:
        name, email = entry
        to_line = ""
        cc_emails = []
    clean_name = name.strip()
    clean_to = to_line.strip() or clean_name
    parsed_emails = parse_email_list(email)
    clean_email = ", ".join(parsed_emails) if parsed_emails else email.strip()
    clean_ccs = parse_email_list(", ".join(cc_emails)) if cc_emails else []
    return clean_name, clean_email, clean_to, clean_ccs


class DataStore(Protocol):
    def list_cards(self) -> List[Card]: ...
    def get_card(self, slug: str) -> Optional[Card]: ...
    def upsert_card(self, card: Card) -> Card: ...
    def rename_card(self, old_slug: str, card: Card) -> Card: ...
    def delete_card(self, slug: str) -> None: ...

    def list_recipients(self, card_slug: str) -> List[Recipient]: ...
    def get_recipient_by_token(self, card_slug: str, token: str) -> Optional[Recipient]: ...
    def add_recipients(
        self, card_slug: str, entries: Iterable[RecipientEntry]
    ) -> List[Recipient]: ...
    def upsert_recipients(
        self, card_slug: str, entries: Iterable[RecipientEntry]
    ) -> Tuple[int, int]: ...
    def delete_recipient(self, card_slug: str, recipient_id: str) -> None: ...
    def record_receipt(
        self, card_slug: str, token: str, event: str
    ) -> Optional[Recipient]: ...

    def list_comments(self, card_slug: str) -> List[Comment]: ...
    def add_comment(
        self,
        card_slug: str,
        author_name: str,
        body: str,
        recipient_id: Optional[str] = None,
    ) -> Comment: ...
    def delete_comment(self, card_slug: str, comment_id: str) -> None: ...


class LocalJsonStore:
    """Thread-safe local JSON repository for offline dev and automated tests."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)
        self._db_path = self._root / "store.json"
        self._lock = threading.RLock()

    def _load(self) -> dict:
        if not self._db_path.exists():
            return {"cards": {}, "recipients": {}, "comments": {}}
        try:
            data = json.loads(self._db_path.read_text())
            data.setdefault("cards", {})
            data.setdefault("recipients", {})
            data.setdefault("comments", {})
            return data
        except (OSError, ValueError):
            return {"cards": {}, "recipients": {}, "comments": {}}

    def _save(self, data: dict) -> None:
        tmp = self._db_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(self._db_path)

    def list_cards(self) -> List[Card]:
        with self._lock:
            data = self._load()
            cards = [Card(**raw) for raw in data["cards"].values()]
            return sorted(cards, key=lambda c: c.updated_at, reverse=True)

    def get_card(self, slug: str) -> Optional[Card]:
        with self._lock:
            raw = self._load()["cards"].get(slug)
            return Card(**raw) if raw else None

    def upsert_card(self, card: Card) -> Card:
        with self._lock:
            data = self._load()
            card.updated_at = utc_now_iso()
            data["cards"][card.slug] = card.model_dump()
            self._save(data)
            return card

    def rename_card(self, old_slug: str, card: Card) -> Card:
        if old_slug == card.slug:
            return self.upsert_card(card)
        with self._lock:
            data = self._load()
            card.updated_at = utc_now_iso()
            data["cards"].pop(old_slug, None)
            data["cards"][card.slug] = card.model_dump()

            old_recs = data["recipients"].pop(old_slug, {})
            new_recs = data["recipients"].setdefault(card.slug, {})
            for rec_id, raw in old_recs.items():
                raw["card_slug"] = card.slug
                new_recs[rec_id] = raw

            old_comments = data["comments"].pop(old_slug, {})
            new_comments = data["comments"].setdefault(card.slug, {})
            for comment_id, raw in old_comments.items():
                raw["card_slug"] = card.slug
                new_comments[comment_id] = raw

            self._save(data)
            return card

    def delete_card(self, slug: str) -> None:
        with self._lock:
            data = self._load()
            data["cards"].pop(slug, None)
            data["recipients"].pop(slug, None)
            data["comments"].pop(slug, None)
            self._save(data)

    def list_recipients(self, card_slug: str) -> List[Recipient]:
        with self._lock:
            raw_map = self._load()["recipients"].get(card_slug, {})
            items = [Recipient(**raw) for raw in raw_map.values()]
            return sorted(items, key=lambda r: r.created_at)

    def get_recipient_by_token(self, card_slug: str, token: str) -> Optional[Recipient]:
        if not token:
            return None
        with self._lock:
            raw_map = self._load()["recipients"].get(card_slug, {})
            for raw in raw_map.values():
                if raw.get("token") == token:
                    return Recipient(**raw)
            return None

    def add_recipients(
        self, card_slug: str, entries: Iterable[RecipientEntry]
    ) -> List[Recipient]:
        created: List[Recipient] = []
        with self._lock:
            data = self._load()
            bucket = data["recipients"].setdefault(card_slug, {})
            for entry in entries:
                clean_name, clean_email, clean_to, clean_ccs = _unpack_entry(entry)
                if not clean_name and not clean_to:
                    continue
                rec = Recipient(
                    id=secrets.token_hex(8),
                    card_slug=card_slug,
                    name=(clean_name or clean_to)[:160],
                    email=clean_email[:500],
                    to_line=clean_to[:200],
                    cc_emails=clean_ccs,
                    token=secrets.token_urlsafe(12),
                )
                bucket[rec.id] = rec.model_dump()
                created.append(rec)
            self._save(data)
        return created

    def upsert_recipients(
        self, card_slug: str, entries: Iterable[RecipientEntry]
    ) -> Tuple[int, int]:
        added = 0
        updated = 0
        with self._lock:
            data = self._load()
            bucket = data["recipients"].setdefault(card_slug, {})
            by_email: dict[str, str] = {}
            for rec_id, raw in bucket.items():
                email_key = canonical_email_key(raw.get("email") or "")
                if email_key:
                    by_email[email_key] = rec_id

            for entry in entries:
                clean_name, clean_email, clean_to, clean_ccs = _unpack_entry(entry)
                if not clean_name and not clean_to:
                    continue
                email_key = canonical_email_key(clean_email)
                existing_id = by_email.get(email_key) if email_key else None
                if existing_id and existing_id in bucket:
                    raw = bucket[existing_id]
                    raw["name"] = (clean_name or clean_to)[:160]
                    raw["to_line"] = clean_to[:200]
                    raw["email"] = clean_email[:500]
                    raw["cc_emails"] = clean_ccs
                    bucket[existing_id] = raw
                    updated += 1
                else:
                    rec = Recipient(
                        id=secrets.token_hex(8),
                        card_slug=card_slug,
                        name=(clean_name or clean_to)[:160],
                        email=clean_email[:500],
                        to_line=clean_to[:200],
                        cc_emails=clean_ccs,
                        token=secrets.token_urlsafe(12),
                    )
                    bucket[rec.id] = rec.model_dump()
                    if email_key:
                        by_email[email_key] = rec.id
                    added += 1
            self._save(data)
        return added, updated

    def delete_recipient(self, card_slug: str, recipient_id: str) -> None:
        with self._lock:
            data = self._load()
            bucket = data["recipients"].get(card_slug, {})
            bucket.pop(recipient_id, None)
            self._save(data)

    def record_receipt(
        self, card_slug: str, token: str, event: str
    ) -> Optional[Recipient]:
        if not token:
            return None
        now = utc_now_iso()
        with self._lock:
            data = self._load()
            bucket = data["recipients"].get(card_slug, {})
            for rec_id, raw in bucket.items():
                if raw.get("token") == token:
                    if event == "opened":
                        raw["first_opened_at"] = raw.get("first_opened_at") or now
                        raw["last_opened_at"] = now
                        raw["open_count"] = int(raw.get("open_count", 0)) + 1
                    elif event == "video_watched":
                        raw["first_opened_at"] = raw.get("first_opened_at") or now
                        raw["last_opened_at"] = now
                        raw["video_watched_at"] = raw.get("video_watched_at") or now
                        raw["video_watch_count"] = int(raw.get("video_watch_count", 0)) + 1
                    bucket[rec_id] = raw
                    self._save(data)
                    return Recipient(**raw)
            return None

    def list_comments(self, card_slug: str) -> List[Comment]:
        with self._lock:
            raw_map = self._load()["comments"].get(card_slug, {})
            items = [Comment(**raw) for raw in raw_map.values()]
            return sorted(items, key=lambda c: c.created_at, reverse=True)

    def add_comment(
        self,
        card_slug: str,
        author_name: str,
        body: str,
        recipient_id: Optional[str] = None,
    ) -> Comment:
        with self._lock:
            data = self._load()
            bucket = data["comments"].setdefault(card_slug, {})
            comment = Comment(
                id=secrets.token_hex(8),
                card_slug=card_slug,
                recipient_id=recipient_id,
                author_name=author_name.strip()[:80],
                body=body.strip()[:1000],
            )
            bucket[comment.id] = comment.model_dump()
            self._save(data)
            return comment

    def delete_comment(self, card_slug: str, comment_id: str) -> None:
        with self._lock:
            data = self._load()
            bucket = data["comments"].get(card_slug, {})
            bucket.pop(comment_id, None)
            self._save(data)


class FirestoreStore:
    """Google Cloud Firestore repository storing cards, recipients, and comments."""

    def __init__(self, project: str, database: str = "(default)") -> None:
        from google.cloud import firestore

        self._firestore = firestore
        self._client = firestore.Client(project=project, database=database)
        self._cards = self._client.collection("cards")

    def _recipients(self, card_slug: str):
        return self._cards.document(card_slug).collection("recipients")

    def _comments(self, card_slug: str):
        return self._cards.document(card_slug).collection("comments")

    def list_cards(self) -> List[Card]:
        docs = self._cards.order_by(
            "updated_at", direction=self._firestore.Query.DESCENDING
        ).stream()
        return [Card(**doc.to_dict()) for doc in docs if doc.exists]

    def get_card(self, slug: str) -> Optional[Card]:
        doc = self._cards.document(slug).get()
        return Card(**doc.to_dict()) if doc.exists else None

    def upsert_card(self, card: Card) -> Card:
        card.updated_at = utc_now_iso()
        self._cards.document(card.slug).set(card.model_dump())
        return card

    def rename_card(self, old_slug: str, card: Card) -> Card:
        if old_slug == card.slug:
            return self.upsert_card(card)
        card.updated_at = utc_now_iso()
        self._cards.document(card.slug).set(card.model_dump())

        for old_col, new_col in (
            (self._recipients(old_slug), self._recipients(card.slug)),
            (self._comments(old_slug), self._comments(card.slug)),
        ):
            batch = self._client.batch()
            ops = 0
            for doc in old_col.stream():
                if not doc.exists:
                    continue
                payload = doc.to_dict() or {}
                payload["card_slug"] = card.slug
                batch.set(new_col.document(doc.id), payload)
                ops += 1
                if ops >= 400:
                    batch.commit()
                    batch = self._client.batch()
                    ops = 0
            if ops:
                batch.commit()

        self.delete_card(old_slug)
        return card

    def delete_card(self, slug: str) -> None:
        for sub in (self._recipients(slug), self._comments(slug)):
            for doc in sub.stream():
                doc.reference.delete()
        self._cards.document(slug).delete()

    def list_recipients(self, card_slug: str) -> List[Recipient]:
        docs = self._recipients(card_slug).order_by("created_at").stream()
        return [Recipient(**doc.to_dict()) for doc in docs if doc.exists]

    def get_recipient_by_token(self, card_slug: str, token: str) -> Optional[Recipient]:
        if not token:
            return None
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = (
            self._recipients(card_slug)
            .where(filter=FieldFilter("token", "==", token))
            .limit(1)
            .stream()
        )
        for doc in docs:
            return Recipient(**doc.to_dict())
        return None

    def add_recipients(
        self, card_slug: str, entries: Iterable[RecipientEntry]
    ) -> List[Recipient]:
        created: List[Recipient] = []
        col = self._recipients(card_slug)
        batch = self._client.batch()
        ops = 0
        for entry in entries:
            clean_name, clean_email, clean_to, clean_ccs = _unpack_entry(entry)
            if not clean_name and not clean_to:
                continue
            rec = Recipient(
                id=secrets.token_hex(8),
                card_slug=card_slug,
                name=(clean_name or clean_to)[:160],
                email=clean_email[:500],
                to_line=clean_to[:200],
                cc_emails=clean_ccs,
                token=secrets.token_urlsafe(12),
            )
            batch.set(col.document(rec.id), rec.model_dump())
            created.append(rec)
            ops += 1
            if ops >= 400:
                batch.commit()
                batch = self._client.batch()
                ops = 0
        if ops:
            batch.commit()
        return created

    def upsert_recipients(
        self, card_slug: str, entries: Iterable[RecipientEntry]
    ) -> Tuple[int, int]:
        col = self._recipients(card_slug)
        by_email: dict[str, str] = {}
        for doc in col.stream():
            raw = doc.to_dict() or {}
            email_key = canonical_email_key(raw.get("email") or "")
            if email_key:
                by_email[email_key] = doc.id

        added = 0
        updated = 0
        batch = self._client.batch()
        ops = 0

        for entry in entries:
            clean_name, clean_email, clean_to, clean_ccs = _unpack_entry(entry)
            if not clean_name and not clean_to:
                continue
            email_key = canonical_email_key(clean_email)
            existing_id = by_email.get(email_key) if email_key else None
            if existing_id:
                batch.update(
                    col.document(existing_id),
                    {
                        "name": (clean_name or clean_to)[:160],
                        "to_line": clean_to[:200],
                        "email": clean_email[:500],
                        "cc_emails": clean_ccs,
                    },
                )
                updated += 1
            else:
                rec = Recipient(
                    id=secrets.token_hex(8),
                    card_slug=card_slug,
                    name=(clean_name or clean_to)[:160],
                    email=clean_email[:500],
                    to_line=clean_to[:200],
                    cc_emails=clean_ccs,
                    token=secrets.token_urlsafe(12),
                )
                batch.set(col.document(rec.id), rec.model_dump())
                if email_key:
                    by_email[email_key] = rec.id
                added += 1
            ops += 1
            if ops >= 400:
                batch.commit()
                batch = self._client.batch()
                ops = 0
        if ops:
            batch.commit()
        return added, updated

    def delete_recipient(self, card_slug: str, recipient_id: str) -> None:
        self._recipients(card_slug).document(recipient_id).delete()

    def record_receipt(
        self, card_slug: str, token: str, event: str
    ) -> Optional[Recipient]:
        if not token:
            return None
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = list(
            self._recipients(card_slug)
            .where(filter=FieldFilter("token", "==", token))
            .limit(1)
            .stream()
        )
        if not docs:
            return None
        doc = docs[0]
        raw = doc.to_dict() or {}
        now = utc_now_iso()
        updates: dict = {"last_opened_at": now}
        if not raw.get("first_opened_at"):
            updates["first_opened_at"] = now
        if event == "opened":
            updates["open_count"] = self._firestore.Increment(1)
        elif event == "video_watched":
            if not raw.get("video_watched_at"):
                updates["video_watched_at"] = now
            updates["video_watch_count"] = self._firestore.Increment(1)
        doc.reference.update(updates)
        refreshed = doc.reference.get()
        return Recipient(**refreshed.to_dict()) if refreshed.exists else None

    def list_comments(self, card_slug: str) -> List[Comment]:
        docs = (
            self._comments(card_slug)
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .stream()
        )
        return [Comment(**doc.to_dict()) for doc in docs if doc.exists]

    def add_comment(
        self,
        card_slug: str,
        author_name: str,
        body: str,
        recipient_id: Optional[str] = None,
    ) -> Comment:
        comment = Comment(
            id=secrets.token_hex(8),
            card_slug=card_slug,
            recipient_id=recipient_id,
            author_name=author_name.strip()[:80],
            body=body.strip()[:1000],
        )
        self._comments(card_slug).document(comment.id).set(comment.model_dump())
        return comment

    def delete_comment(self, card_slug: str, comment_id: str) -> None:
        self._comments(card_slug).document(comment_id).delete()


def build_data_store(settings: Settings) -> DataStore:
    if settings.storage_backend == "gcp":
        return FirestoreStore(
            project=settings.gcp_project,
            database=settings.firestore_database,
        )
    return LocalJsonStore(settings.local_data_dir)

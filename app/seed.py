from __future__ import annotations

from app.models import Card, DEFAULT_DEMO_PHOTO_URL
from app.repositories import DataStore

DEMO_SLUG = "winter-2026"


def ensure_demo_card(store: DataStore) -> Card:
    cards = store.list_cards()
    if cards:
        return cards[0]

    demo = Card(
        slug=DEMO_SLUG,
        title="Warmest Wishes",
        subtitle="WINTER 2026",
        message=(
            "Wishing you a cozy, laughter-filled holiday season and a bright start to the new year.\n\n"
            "This past year brought so many small adventures, late dinners, and moments we are grateful "
            "to have shared with the people we love most. Whether we are near or far this winter, "
            "we are raising a mug of something warm to you.\n\n"
            "Drop a note in the guestbook below—we would love to hear how your year has been!"
        ),
        signature="With warmth & joy,",
        sender_name="The Blankbits Family",
        theme="evergreen",
        photo_url=DEFAULT_DEMO_PHOTO_URL,
        comments_enabled=True,
    )
    store.upsert_card(demo)
    store.add_recipients(
        DEMO_SLUG,
        [
            ("Alex & Jordan", "alex@example.com", "Alex & Jordan"),
            ("Grandma Rose", "rose@example.com", "Grandma Rose"),
        ],
    )
    store.add_comment(
        DEMO_SLUG,
        author_name="Aunt Clara",
        body="Such a lovely card! Wishing you all the happiest holidays from Vermont.",
    )
    return demo

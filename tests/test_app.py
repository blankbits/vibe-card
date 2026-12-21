from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app, extract_first_name, parse_recipient_lines


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        storage_backend="local",
        gcp_project="blankbits",
        firestore_database="(default)",
        gcs_bucket="",
        admin_password="test-secret-passphrase",
        session_secret="unit-test-session-secret",
        local_data_dir=tmp_path,
        is_cloud_run=False,
    )
    app = create_app(settings=settings)
    return TestClient(app)


def login_admin(client: TestClient) -> None:
    resp = client.post(
        "/admin/login",
        data={"password": "test-secret-passphrase"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"


def test_home_seeds_demo_card_and_healthz(client: TestClient) -> None:
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert "Warmest Wishes" in home.text
    assert "/c/winter-2026" in home.text


def test_card_shows_message_directly_below_photo_without_flip(client: TestClient) -> None:
    client.get("/")  # seed winter-2026
    page = client.get("/c/winter-2026")
    assert page.status_code == 200
    assert "card-photo" in page.text
    assert "card-message-section" in page.text
    assert page.text.index("card-photo") < page.text.index("card-message-section")
    assert "flip-to-back-btn" not in page.text
    assert "tab-back" not in page.text


def test_admin_auth_protects_dashboard_and_csv(client: TestClient) -> None:
    unauth = client.get("/admin", follow_redirects=False)
    assert unauth.status_code == 303
    assert unauth.headers["location"] == "/admin/login"

    unauth_csv = client.get("/admin/cards/winter-2026/recipients.csv", follow_redirects=False)
    assert unauth_csv.status_code == 303
    assert unauth_csv.headers["location"] == "/admin/login"

    bad = client.post("/admin/login", data={"password": "wrong"})
    assert bad.status_code == 401

    login_admin(client)
    ok = client.get("/admin")
    assert ok.status_code == 200
    assert "Vibe Card Studio" in ok.text
    assert "Gmail Mail Merge" in ok.text


def test_card_creation_media_upload_and_range_streaming(client: TestClient) -> None:
    login_admin(client)

    fake_jpeg = b"\xff\xd8\xff\xe0" + b"0123456789" * 20
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"abcdefghij" * 50

    resp = client.post(
        "/admin/cards",
        data={
            "slug": "new-year-2027",
            "title": "Happy New Year",
            "subtitle": "NEW YEAR 2027",
            "message": "Cheers to a wonderful year ahead!\n\nSee you soon.",
            "signature": "Warmly,",
            "sender_name": "Peter",
            "theme": "crimson",
            "comments_enabled": "1",
        },
        files={
            "photo_file": ("family.jpg", fake_jpeg, "image/jpeg"),
            "video_file": ("hello.mp4", fake_mp4, "video/mp4"),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "card_slug=new-year-2027" in resp.headers["location"]

    card_page = client.get("/c/new-year-2027")
    assert card_page.status_code == 200
    assert "Happy New Year" in card_page.text
    assert "Video Greeting Below" in card_page.text

    card = client.app.state.store.get_card("new-year-2027")
    assert card is not None
    assert card.photo_key is not None
    assert card.video_key is not None

    photo_res = client.get(f"/media/{card.photo_key}")
    assert photo_res.status_code == 200
    assert photo_res.headers["content-type"] == "image/jpeg"
    assert photo_res.content == fake_jpeg

    range_res = client.get(
        f"/media/{card.video_key}",
        headers={"Range": "bytes=0-19"},
    )
    assert range_res.status_code == 206
    assert range_res.headers["content-range"] == f"bytes 0-19/{len(fake_mp4)}"
    assert range_res.content == fake_mp4[:20]


def test_recipient_read_and_video_receipts_are_bot_safe(client: TestClient) -> None:
    login_admin(client)
    client.get("/")

    add_resp = client.post(
        "/admin/cards/winter-2026/recipients",
        data={"recipient_lines": "Mom & Dad <parents@example.com>\nSam"},
        follow_redirects=False,
    )
    assert add_resp.status_code == 303

    recipients = client.app.state.store.list_recipients("winter-2026")
    mom = next(r for r in recipients if r.name == "Mom & Dad")
    assert mom.open_count == 0

    page = client.get(f"/c/winter-2026?t={mom.token}")
    assert page.status_code == 200
    assert "For Mom &amp; Dad" in page.text
    refreshed = client.app.state.store.get_recipient_by_token("winter-2026", mom.token)
    assert refreshed is not None
    assert refreshed.open_count == 0

    r1 = client.post(
        "/api/cards/winter-2026/receipt",
        json={"token": mom.token, "event": "opened"},
    )
    assert r1.status_code == 200
    assert r1.json()["tracked"] is True
    assert r1.json()["open_count"] == 1

    r2 = client.post(
        "/api/cards/winter-2026/receipt",
        json={"token": mom.token, "event": "video_watched"},
    )
    assert r2.status_code == 200
    assert r2.json()["video_watch_count"] == 1

    dashboard = client.get("/admin?card_slug=winter-2026")
    assert "Opened (1x)" in dashboard.text
    assert "Watched Video (1x)" in dashboard.text
    assert "https://mail.google.com/mail/?view=cm" in dashboard.text


def test_gmail_mail_merge_csv_export_and_csv_parsing(client: TestClient) -> None:
    assert extract_first_name("Maya Lin") == "Maya"
    assert extract_first_name("Alex & Jordan") == "Alex & Jordan"

    parsed = parse_recipient_lines(
        "First Name,Last Name,Email\n"
        "Maya,Lin,maya@example.com\n"
        "Uncle Bob,bob@example.com\n"
        "=HYPERLINK(1) <formula@example.com>\n"
    )
    assert parsed == [
        ("Maya Lin", "maya@example.com"),
        ("Uncle Bob", "bob@example.com"),
        ("=HYPERLINK(1)", "formula@example.com"),
    ]

    login_admin(client)
    client.get("/")
    client.post(
        "/admin/cards/winter-2026/recipients",
        data={
            "recipient_lines": (
                "First Name,Last Name,Email\n"
                "Maya,Lin,maya@example.com\n"
                "=EVIL <evil@example.com>"
            )
        },
        follow_redirects=False,
    )

    csv_resp = client.get("/admin/cards/winter-2026/recipients.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "winter-2026-gmail-mail-merge.csv" in csv_resp.headers["content-disposition"]

    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    maya_row = next(r for r in rows if r["Email"] == "maya@example.com")
    assert maya_row["First Name"] == "Maya"
    assert maya_row["Full Name"] == "Maya Lin"
    assert "/c/winter-2026?t=" in maya_row["Card Link"]
    assert maya_row["Opened"] == "No"

    alex_row = next(r for r in rows if r["Full Name"] == "Alex & Jordan")
    assert alex_row["First Name"] == "Alex & Jordan"

    evil_row = next(r for r in rows if r["Email"] == "evil@example.com")
    assert evil_row["Full Name"].startswith("'")


def test_guestbook_comments_and_moderation(client: TestClient) -> None:
    login_admin(client)
    client.get("/")

    post_res = client.post(
        "/c/winter-2026/comments",
        data={"author_name": "Cousin Leo", "body": "Loved the porch photo!"},
        headers={"HX-Request": "true"},
    )
    assert post_res.status_code == 200
    assert "Cousin Leo" in post_res.text
    assert "Loved the porch photo!" in post_res.text

    comments = client.app.state.store.list_comments("winter-2026")
    leo_comment = next(c for c in comments if c.author_name == "Cousin Leo")

    del_res = client.post(
        f"/admin/cards/winter-2026/comments/{leo_comment.id}/delete",
        follow_redirects=False,
    )
    assert del_res.status_code == 303

    remaining = client.app.state.store.list_comments("winter-2026")
    assert all(c.id != leo_comment.id for c in remaining)

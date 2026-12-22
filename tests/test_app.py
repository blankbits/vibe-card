from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app, extract_first_name, parse_cc_emails, parse_recipient_lines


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


def test_home_seeds_demo_card_and_has_snowflake_no_vibe_card_branding(client: TestClient) -> None:
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert "Warmest Wishes" in home.text
    assert "/c/winter-2026" in home.text
    assert "brand-home-icon" in home.text
    assert "vibe card" not in home.text.lower()

    card_page = client.get("/c/winter-2026")
    assert card_page.status_code == 200
    assert "brand-home-icon" in card_page.text
    assert "wax-snowflake" in card_page.text
    assert "vibe card" not in card_page.text.lower()

    login_page = client.get("/admin/login")
    assert login_page.status_code == 200
    assert "admin-snowflake" in login_page.text
    assert "vibe card" not in login_page.text.lower()

    login_admin(client)
    admin_page = client.get("/admin")
    assert admin_page.status_code == 200
    assert "Sender Studio" in admin_page.text
    assert "admin-snowflake" in admin_page.text
    assert "vibe card" not in admin_page.text.lower()


def test_card_shows_message_directly_below_photo_without_flip(client: TestClient) -> None:
    client.get("/")
    login_admin(client)
    page = client.get("/c/winter-2026")
    assert page.status_code == 200
    assert "card-photo" in page.text
    assert "card-message-section" in page.text
    assert page.text.index("card-photo") < page.text.index("card-message-section")
    assert "flip-to-back-btn" not in page.text
    assert "tab-back" not in page.text
    assert "Edit in Studio" not in page.text
    assert "WINTER 2026" not in page.text
    assert "Leave a Note" in page.text
    assert "Leave a Holiday Note" not in page.text


def test_admin_auth_protects_dashboard_and_csv(client: TestClient) -> None:
    unauth = client.get("/admin", follow_redirects=False)
    assert unauth.status_code == 303
    assert unauth.headers["location"] == "/admin/login"

    unauth_csv = client.get("/admin/cards/winter-2026/recipients.csv", follow_redirects=False)
    assert unauth_csv.status_code == 303
    assert unauth_csv.headers["location"] == "/admin/login"

    unauth_cc = client.post(
        "/admin/cards/winter-2026/mail-merge-settings",
        data={"cc_emails": "partner@example.com"},
        follow_redirects=False,
    )
    assert unauth_cc.status_code == 303
    assert unauth_cc.headers["location"] == "/admin/login"

    bad = client.post("/admin/login", data={"password": "wrong"})
    assert bad.status_code == 401

    login_admin(client)
    ok = client.get("/admin")
    assert ok.status_code == 200
    assert "Sender Studio" in ok.text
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
    assert "Dear Mom &amp; Dad," in page.text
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


def test_csv_to_column_upload_and_configurable_cc_mail_merge(client: TestClient) -> None:
    assert extract_first_name("Maya Lin") == "Maya"
    assert extract_first_name("Alex & Jordan") == "Alex & Jordan"
    assert parse_cc_emails("spouse@example.com; co@example.com, SPOUSE@example.com, invalid") == [
        "spouse@example.com",
        "co@example.com",
    ]

    parsed_sheet = parse_recipient_lines(
        "To,Email,Family / Side,CC\n"
        "Aunt Sarah & Uncle Tom,sarah@example.com,Peter,rsenturia@gmail.com\n"
        "\"Dear Maya,\",maya@example.com,Rachel,rsenturia@gmail.com\n"
    )
    assert parsed_sheet == [
        ("Aunt Sarah & Uncle Tom", "sarah@example.com", "Aunt Sarah & Uncle Tom", ["rsenturia@gmail.com"]),
        ("Maya", "maya@example.com", "Dear Maya,", ["rsenturia@gmail.com"]),
    ]

    parsed_to_only = parse_recipient_lines("To,Email\n\"Dear Uncle Ben,\",ben@example.com\n")
    assert parsed_to_only == [("Uncle Ben", "ben@example.com", "Dear Uncle Ben,", [])]

    login_admin(client)
    client.get("/")

    # Sample CSV matches streamlined To,Email,CC format
    sample_resp = client.get("/admin/cards/winter-2026/recipients-sample.csv")
    assert sample_resp.status_code == 200
    assert sample_resp.text.splitlines()[0] == "To,Email,CC"

    # Upload exact Google Sheet CSV export (To,Email,Family / Side,CC) without changes
    csv_bytes = (
        "To,Email,Family / Side,CC\n"
        "Aunt Sarah & Uncle Tom,sarah@example.com,Peter,rsenturia@gmail.com\n"
        "\"Dear Maya,\",maya@example.com,Rachel,rsenturia@gmail.com\n"
        "=EVIL,evil@example.com,Peter,rsenturia@gmail.com\n"
    ).encode("utf-8")
    upload_resp = client.post(
        "/admin/cards/winter-2026/recipients",
        files={"csv_file": ("Holiday Card List.csv", csv_bytes, "text/csv")},
        follow_redirects=False,
    )
    assert upload_resp.status_code == 303

    # Uniform CC from uploaded CSV auto-populates card default CC
    card_after_upload = client.app.state.store.get_card("winter-2026")
    assert card_after_upload is not None
    assert card_after_upload.cc_emails == ["rsenturia@gmail.com"]

    recipients = client.app.state.store.list_recipients("winter-2026")
    sarah = next(r for r in recipients if r.email == "sarah@example.com")
    maya = next(r for r in recipients if r.email == "maya@example.com")
    assert sarah.to_line == "Aunt Sarah & Uncle Tom"
    assert sarah.cc_emails == ["rsenturia@gmail.com"]
    assert sarah.card_salutation() == "Dear Aunt Sarah & Uncle Tom,"
    assert maya.card_salutation() == "Dear Maya,"

    # Re-uploading an edited CSV upserts by email and preserves original token & receipts
    client.post("/api/cards/winter-2026/receipt", json={"token": sarah.token, "event": "opened"})
    reupload_csv = (
        "To,Email,Family / Side,CC\n"
        "Sarah & Tom,sarah@example.com,Peter,rsenturia@gmail.com\n"
    ).encode("utf-8")
    reupload_resp = client.post(
        "/admin/cards/winter-2026/recipients",
        files={"csv_file": ("Holiday Card List.csv", reupload_csv, "text/csv")},
        follow_redirects=False,
    )
    assert reupload_resp.status_code == 303
    sarah_matches = [r for r in client.app.state.store.list_recipients("winter-2026") if r.email == "sarah@example.com"]
    assert len(sarah_matches) == 1
    assert sarah_matches[0].token == sarah.token
    assert sarah_matches[0].open_count == 1
    assert sarah_matches[0].to_line == "Sarah & Tom"

    # Card page renders the CSV "To" greeting directly without doubling "Dear"
    sarah_page = client.get(f"/c/winter-2026?t={sarah.token}")
    assert "For Sarah &amp; Tom" in sarah_page.text
    assert "Dear Sarah &amp; Tom," in sarah_page.text

    maya_page = client.get(f"/c/winter-2026?t={maya.token}")
    assert "For Maya" in maya_page.text
    assert "Dear Maya," in maya_page.text
    assert "Dear Dear Maya" not in maya_page.text

    # Exported temporary mail-merge CSV uses streamlined To,Email,CC,Card Link schema
    initial_csv = client.get("/admin/cards/winter-2026/recipients.csv")
    assert initial_csv.status_code == 200
    initial_rows = list(csv.DictReader(io.StringIO(initial_csv.text)))
    assert list(initial_rows[0].keys())[:4] == ["To", "Email", "CC", "Card Link"]
    sarah_row = next(r for r in initial_rows if r["Email"] == "sarah@example.com")
    assert sarah_row["To"] == "Sarah & Tom"
    assert sarah_row["CC"] == "rsenturia@gmail.com"
    assert "/c/winter-2026?t=" in sarah_row["Card Link"]

    evil_row = next(r for r in initial_rows if r["Email"] == "evil@example.com")
    assert evil_row["To"].startswith("'")

    # Updating shared CC addresses in Sender Studio updates card & all recipients
    cc_resp = client.post(
        "/admin/cards/winter-2026/mail-merge-settings",
        data={"cc_emails": "partner@example.com, family@example.com"},
        follow_redirects=False,
    )
    assert cc_resp.status_code == 303

    # Verify saving card edits preserves configured cc_emails
    client.post(
        "/admin/cards",
        data={
            "existing_slug": "winter-2026",
            "title": "Warmest Wishes",
            "subtitle": "WINTER 2026",
            "message": "Updated holiday note.",
            "signature": "With warmth & joy,",
            "sender_name": "The Blankbits Family",
            "theme": "evergreen",
            "comments_enabled": "1",
            "allow_photo_download": "1",
        },
        follow_redirects=False,
    )
    saved_card = client.app.state.store.get_card("winter-2026")
    assert saved_card is not None
    assert saved_card.cc_emails == ["partner@example.com", "family@example.com"]

    csv_resp = client.get("/admin/cards/winter-2026/recipients.csv")
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) >= 3
    for row in rows:
        assert row["CC"] == "partner@example.com, family@example.com"

    # Admin page wires CC into Gmail compose URLs, merge template, and Apps Script
    import html
    admin_html = client.get("/admin?card_slug=winter-2026").text
    assert "cc=partner%40example.com%2C+family%40example.com" in admin_html
    assert "CC: partner@example.com, family@example.com" in admin_html
    assert 'const DEFAULT_CC = "partner@example.com, family@example.com";' in html.unescape(admin_html)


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


def test_immediate_photo_upload_existing_and_draft_cards(client: TestClient) -> None:
    fake_png = b"\x89PNG\r\n\x1a\n" + b"1234567890" * 12

    # Unauthenticated request rejected
    unauth = client.post(
        "/admin/uploads/photo",
        files={"photo_file": ("pic.png", fake_png, "image/png")},
    )
    assert unauth.status_code == 401

    login_admin(client)
    client.get("/")  # seed winter-2026

    # Invalid file type rejected with 400 JSON error
    bad_type = client.post(
        "/admin/uploads/photo",
        files={"photo_file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_type.status_code == 400
    assert bad_type.json()["ok"] is False

    # Existing card: upload immediately saves to media store AND persists photo_key on card
    up_existing = client.post(
        "/admin/uploads/photo",
        data={"card_slug": "winter-2026"},
        files={"photo_file": ("porch.png", fake_png, "image/png")},
    )
    assert up_existing.status_code == 200
    payload = up_existing.json()
    assert payload["ok"] is True
    assert payload["persisted_to_card"] is True
    assert payload["photo_url"].startswith("/media/cards/winter-2026/photo-")

    card = client.app.state.store.get_card("winter-2026")
    assert card is not None
    assert card.photo_key == payload["photo_key"]
    assert client.get(payload["photo_url"]).content == fake_png

    # New draft card: upload immediately, then submit card form with uploaded_photo_key
    up_draft = client.post(
        "/admin/uploads/photo",
        files={"photo_file": ("snow.png", fake_png, "image/png")},
    )
    assert up_draft.status_code == 200
    draft_payload = up_draft.json()
    assert draft_payload["ok"] is True
    assert draft_payload["persisted_to_card"] is False

    create_resp = client.post(
        "/admin/cards",
        data={
            "slug": "ski-trip-2026",
            "title": "Mountain Wishes",
            "subtitle": "WINTER 2026",
            "message": "Happy holidays from the slopes!",
            "signature": "Cheers,",
            "sender_name": "Peter",
            "theme": "frost-blue",
            "comments_enabled": "1",
            "uploaded_photo_key": draft_payload["photo_key"],
        },
        follow_redirects=False,
    )
    assert create_resp.status_code == 303
    new_card = client.app.state.store.get_card("ski-trip-2026")
    assert new_card is not None
    assert new_card.photo_key == draft_payload["photo_key"]
    assert new_card.theme == "frost-blue"
    assert "theme-frost-blue" in client.get("/c/ski-trip-2026").text


def test_photo_lightbox_and_save_photo_toggle(client: TestClient) -> None:
    login_admin(client)
    client.get("/")  # seed winter-2026

    # Default card has lightbox, zoom controls, and Save Photo button enabled
    card_html = client.get("/c/winter-2026").text
    assert 'id="photo-lightbox"' in card_html
    assert 'id="photo-zoom-btn"' in card_html
    assert 'id="lightbox-zoom-in"' in card_html
    assert 'id="lightbox-download-btn"' in card_html

    # Upload a photo and verify ?download=1 sends Content-Disposition: attachment
    fake_jpg = b"\xff\xd8\xff\xe0" + b"abcd" * 20
    up = client.post(
        "/admin/uploads/photo",
        data={"card_slug": "winter-2026"},
        files={"photo_file": ("family.jpg", fake_jpg, "image/jpeg")},
    )
    assert up.status_code == 200
    photo_url = up.json()["photo_url"]
    dl = client.get(f"{photo_url}?download=1")
    assert dl.status_code == 200
    assert "attachment" in dl.headers.get("content-disposition", "")
    assert dl.content == fake_jpg

    # Disabling allow_photo_download hides Save Photo while preserving lightbox zoom
    client.post(
        "/admin/cards",
        data={
            "existing_slug": "winter-2026",
            "title": "Warmest Wishes",
            "subtitle": "WINTER 2026",
            "message": "Cozy wishes!",
            "signature": "Love,",
            "sender_name": "The Blankbits Family",
            "theme": "frost-blue",
            "comments_enabled": "1",
        },
        follow_redirects=False,
    )
    updated_html = client.get("/c/winter-2026").text
    assert 'id="photo-lightbox"' in updated_html
    assert 'id="lightbox-download-btn"' not in updated_html



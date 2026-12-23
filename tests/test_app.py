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
    assert ">Open Card<" in home.text
    assert "Open Holiday Card" not in home.text
    assert "brand-home-icon" in home.text
    assert "%3Crect x='4' y='12' width='56' height='40' rx='6' fill='%237ba8cc' stroke='%23e6eef5'" in home.text
    assert "%3Ctext" not in home.text.lower()
    assert "snow-canvas" not in home.text
    assert "toggle-snow-btn" not in home.text
    assert "Pause Snow" not in home.text
    assert "Manage Cards &amp; Receipts" not in home.text
    assert "vibe card" not in home.text.lower()

    card_page = client.get("/c/winter-2026")
    assert card_page.status_code == 200
    assert "brand-home-icon" in card_page.text
    assert "wax-snowflake" in card_page.text
    assert "snow-canvas" in card_page.text
    assert "toggle-snow-btn" in card_page.text
    assert "You've Received a Card" in card_page.text
    assert "You've Received a Holiday Card" not in card_page.text
    assert "Uncle Sam" not in card_page.text
    assert "Write a warm note back" not in card_page.text
    assert "For [To]" not in card_page.text
    assert "Dear [To]," not in card_page.text
    assert "vibe card" not in card_page.text.lower()

    preview_page = client.get("/c/winter-2026?preview=1")
    assert preview_page.status_code == 200
    assert "For [To]" in preview_page.text
    assert "Dear [To]," in preview_page.text
    assert 'data-preview-mode="true"' in preview_page.text

    login_page = client.get("/admin/login")
    assert login_page.status_code == 200
    assert "admin-home-icon" in login_page.text
    assert "Back to Holiday Card" not in login_page.text
    assert "admin-pencil" not in login_page.text
    assert "admin-snowflake" not in login_page.text
    assert "Sender Studio" not in login_page.text
    assert "Holiday Card Studio" not in login_page.text
    assert "vibe card" not in login_page.text.lower()

    login_admin(client)
    admin_page = client.get("/admin")
    assert admin_page.status_code == 200
    assert "Sender Studio" in admin_page.text
    assert "admin-home-icon" in admin_page.text
    assert "admin-pencil" not in admin_page.text
    assert "admin-snowflake" not in admin_page.text
    assert "Holiday Card Studio" not in admin_page.text
    assert "Season / Subtitle" not in admin_page.text
    assert "Personal Holiday Note" not in admin_page.text
    assert "Card Name" in admin_page.text
    assert "Card Headline" in admin_page.text
    assert admin_page.text.index("Card Name") < admin_page.text.index("Card Headline")
    assert "Personal Note" in admin_page.text
    assert 'id="card-intro-text"' in admin_page.text
    assert "Card Content &amp; Media" not in admin_page.text
    assert "Personalized Links &amp; Read Receipts" not in admin_page.text
    assert '<h1 class="panel-title">Card Content</h1>' in admin_page.text
    assert '<code class="slug-badge">/c/winter-2026</code>' not in admin_page.text
    assert 'id="select-card-panel"' not in admin_page.text
    assert 'id="card-switcher-select"' in admin_page.text
    assert admin_page.text.index('id="card-switcher-select"') < admin_page.text.index("Preview Card")
    assert "winter-2026" in admin_page.text
    assert 'class="theme-picker-row"' in admin_page.text
    assert 'id="theme-swatch-preview"' in admin_page.text
    assert "linear-gradient(" not in admin_page.text
    assert "radial-gradient(" not in admin_page.text
    assert ">Evergreen &amp; Champagne Gold<" in admin_page.text
    assert "Crimson &amp; Ivory" not in admin_page.text
    assert "Deep forest pine envelope" not in admin_page.text
    assert 'class="admin-stack"' in admin_page.text
    assert 'class="admin-grid"' not in admin_page.text
    assert 'id="recipients-table"' not in admin_page.text
    assert 'id="read-receipts-panel"' in admin_page.text
    assert 'id="receipt-tracking-table"' in admin_page.text
    assert 'data-sort-key="recipient"' in admin_page.text
    assert 'data-sort-key="opened"' in admin_page.text
    assert 'data-sort-key="video"' in admin_page.text
    assert 'class="mini-btn">Open</a>' not in admin_page.text
    assert '>Remove</button>' in admin_page.text
    assert '>&times;</button>' not in admin_page.text
    assert 'class="rec-to"' not in admin_page.text
    assert "storage-pill" not in admin_page.text
    assert "Local Dev Storage" not in admin_page.text
    assert admin_page.text.index('id="comments-panel"') < admin_page.text.index('id="read-receipts-panel"')
    assert "vibe card" not in admin_page.text.lower()

    # Editing landing page intro text in Sender Studio updates the home page
    save_intro = client.post(
        "/admin/cards",
        data={
            "existing_slug": "winter-2026",
            "subtitle": "winter-2026",
            "title": "Warmest Wishes",
            "intro_text": "Welcome to our annual family card archive — open the envelope below!",
            "message": "Happy holidays!",
            "signature": "With love,",
            "sender_name": "The Brandt & Senturia Family",
            "theme": "frost-blue",
            "comments_enabled": "1",
            "allow_photo_download": "1",
        },
        follow_redirects=False,
    )
    assert save_intro.status_code == 303
    updated_home = client.get("/")
    assert "Welcome to our annual family card archive — open the envelope below!" in updated_home.text
    assert 'class="page-card theme-winter-sky"' in updated_home.text


def test_renaming_card_name_updates_url_and_validates_url_format(client: TestClient) -> None:
    from app.models import is_valid_card_name

    assert is_valid_card_name("winter-2026") is True
    assert is_valid_card_name("new-year-2027") is True
    assert is_valid_card_name("spring2027") is True
    assert is_valid_card_name("Winter 2026") is False
    assert is_valid_card_name("Winter-2026") is False
    assert is_valid_card_name("winter 2026") is False
    assert is_valid_card_name("holidays-2026!") is False
    assert is_valid_card_name("2026/2027") is False
    assert is_valid_card_name("holiday_2026") is False
    assert is_valid_card_name("-leading-hyphen") is False
    assert is_valid_card_name("double--hyphen") is False
    assert is_valid_card_name("   ") is False

    login_admin(client)
    client.get("/")  # seed winter-2026

    # Invalid Card Name (uppercase / spaces / punctuation) is rejected without mutating or renaming the card
    for bad_name in ("Holidays 2026", "Winter-2026", "holidays-2026!"):
        bad_resp = client.post(
            "/admin/cards",
            data={
                "existing_slug": "winter-2026",
                "subtitle": bad_name,
                "title": "Happy Holidays",
                "intro_text": "Open our card!",
                "message": "Warm wishes!",
                "signature": "With love,",
                "sender_name": "The Brandt & Senturia Family",
                "theme": "frost-blue",
                "comments_enabled": "1",
                "allow_photo_download": "1",
            },
            follow_redirects=False,
        )
        assert bad_resp.status_code == 303
        assert "error=" in bad_resp.headers["location"]
        unchanged = client.app.state.store.get_card("winter-2026")
        assert unchanged is not None
        assert unchanged.subtitle == "winter-2026"

    err_page = client.get(bad_resp.headers["location"])
    assert "admin-notice-error" in err_page.text

    # Add a recipient with a read receipt and a guestbook comment before renaming
    client.post(
        "/admin/cards/winter-2026/recipients",
        data={"recipient_lines": "To\tEmail\nAunt Clara\tclara@example.com"},
        follow_redirects=False,
    )
    clara = next(r for r in client.app.state.store.list_recipients("winter-2026") if r.email == "clara@example.com")
    client.post("/api/cards/winter-2026/receipt", json={"token": clara.token, "event": "opened"})
    client.post(
        "/c/winter-2026/comments",
        data={"author_name": "Aunt Clara", "body": "Lovely photo!", "token": clara.token},
    )

    # Rename Card Name (subtitle) from winter-2026 -> holidays-2026
    rename_resp = client.post(
        "/admin/cards",
        data={
            "existing_slug": "winter-2026",
            "subtitle": "holidays-2026",
            "title": "Happy Holidays",
            "intro_text": "Open our card!",
            "message": "Warm wishes!",
            "signature": "With love,",
            "sender_name": "The Brandt & Senturia Family",
            "theme": "frost-blue",
            "comments_enabled": "1",
            "allow_photo_download": "1",
        },
        follow_redirects=False,
    )
    assert rename_resp.status_code == 303
    assert "card_slug=holidays-2026" in rename_resp.headers["location"]

    # Card moved to new slug with recipients, receipt counts, and comments preserved
    assert client.app.state.store.get_card("winter-2026") is None
    renamed = client.app.state.store.get_card("holidays-2026")
    assert renamed is not None
    assert renamed.subtitle == "holidays-2026"
    assert "winter-2026" in renamed.previous_slugs

    moved_recs = client.app.state.store.list_recipients("holidays-2026")
    moved_clara = next(r for r in moved_recs if r.email == "clara@example.com")
    assert moved_clara.card_slug == "holidays-2026"
    assert moved_clara.token == clara.token
    assert moved_clara.open_count == 1

    moved_comments = client.app.state.store.list_comments("holidays-2026")
    assert any(c.body == "Lovely photo!" and c.card_slug == "holidays-2026" for c in moved_comments)

    # New URL renders cleanly with personalized token and comment
    new_card_page = client.get(f"/c/holidays-2026?t={clara.token}")
    assert new_card_page.status_code == 200
    assert "For Aunt Clara" in new_card_page.text
    assert "Lovely photo!" in new_card_page.text

    # Old URL redirects gracefully to the new URL preserving the recipient token
    old_url_resp = client.get(f"/c/winter-2026?t={clara.token}", follow_redirects=False)
    assert old_url_resp.status_code == 302
    assert old_url_resp.headers["location"] == f"/c/holidays-2026?t={clara.token}"

    # Exported TSV uses the new card URL
    tsv_resp = client.get("/admin/cards/holidays-2026/recipients.tsv")
    assert f"/c/holidays-2026?t={clara.token}" in tsv_resp.text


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


def test_admin_auth_protects_dashboard_and_tsv(client: TestClient) -> None:
    unauth = client.get("/admin", follow_redirects=False)
    assert unauth.status_code == 303
    assert unauth.headers["location"] == "/admin/login"

    unauth_tsv = client.get("/admin/cards/winter-2026/recipients.tsv", follow_redirects=False)
    assert unauth_tsv.status_code == 303
    assert unauth_tsv.headers["location"] == "/admin/login"

    unauth_csv = client.get("/admin/cards/winter-2026/recipients.csv", follow_redirects=False)
    assert unauth_csv.status_code == 303
    assert unauth_csv.headers["location"] == "/admin/login"

    bad = client.post("/admin/login", data={"password": "wrong"})
    assert bad.status_code == 401

    login_admin(client)
    ok = client.get("/admin")
    assert ok.status_code == 200
    assert "Sender Studio" in ok.text
    assert "Gmail Mail Merge" in ok.text
    assert "Download Gmail Merge TSV" in ok.text
    assert "mail-merge-settings" not in ok.text
    assert "cc-emails-input" not in ok.text

    # Web-app CC configuration endpoint is removed
    removed_cc = client.post(
        "/admin/cards/winter-2026/mail-merge-settings",
        data={"cc_emails": "partner@example.com"},
        follow_redirects=False,
    )
    assert removed_cc.status_code == 404


def test_card_creation_media_upload_and_range_streaming(client: TestClient) -> None:
    login_admin(client)

    fake_jpeg = b"\xff\xd8\xff\xe0" + b"0123456789" * 20
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"abcdefghij" * 50

    resp = client.post(
        "/admin/cards",
        data={
            "slug": "new-year-2027",
            "title": "Happy New Year",
            "subtitle": "new-year-2027",
            "message": "Cheers to a wonderful year ahead!\n\nSee you soon.",
            "signature": "Warmly,",
            "sender_name": "Peter",
            "theme": "winter-sky",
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
    assert "Be the first to sign the guestbook." in card_page.text
    assert "holiday guestbook" not in card_page.text.lower()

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
    assert 'class="rec-time" datetime="' in dashboard.text
    assert 'data-utc-ts="' in dashboard.text
    assert 'class="admin-comment-main"' in dashboard.text
    assert 'class="comment-time" datetime="' in dashboard.text
    assert "https://mail.google.com/mail/?view=cm" in dashboard.text

    card_html = client.get("/c/winter-2026").text
    assert 'class="comment-time" datetime="' in card_html
    assert 'data-utc-ts="' in card_html


def test_tsv_multi_email_and_cc_upload_and_mail_merge(client: TestClient) -> None:
    assert extract_first_name("Maya Lin") == "Maya"
    assert extract_first_name("Alex & Jordan") == "Alex & Jordan"
    assert parse_cc_emails("spouse@example.com; co@example.com, SPOUSE@example.com, invalid") == [
        "spouse@example.com",
        "co@example.com",
    ]

    # Parse Google Sheet TSV export (To\tEmail\tCC\tFamily / Side) with comma-separated multiple Email & CC values
    parsed_sheet = parse_recipient_lines(
        "To\tEmail\tCC\tFamily / Side\n"
        "Aunt Sarah & Uncle Tom\tsarah@example.com, tom@example.com\trsenturia@gmail.com, peter@example.com\tPeter\n"
        "Dear Maya,\tmaya@example.com\trsenturia@gmail.com\tRachel\n"
    )
    assert parsed_sheet == [
        (
            "Aunt Sarah & Uncle Tom",
            "sarah@example.com, tom@example.com",
            "Aunt Sarah & Uncle Tom",
            ["rsenturia@gmail.com", "peter@example.com"],
        ),
        ("Maya", "maya@example.com", "Dear Maya,", ["rsenturia@gmail.com"]),
    ]

    # Headerless TSV with multiple emails and CCs
    parsed_headerless_tsv = parse_recipient_lines(
        "Dear Uncle Ben,\tben@example.com, aunt@example.com\tcc1@example.com, cc2@example.com\n"
    )
    assert parsed_headerless_tsv == [
        ("Uncle Ben", "ben@example.com, aunt@example.com", "Dear Uncle Ben,", ["cc1@example.com", "cc2@example.com"])
    ]

    # Legacy CSV fallback still works
    parsed_csv_fallback = parse_recipient_lines('To,Email\n"Dear Uncle Ben,",ben@example.com\n')
    assert parsed_csv_fallback == [("Uncle Ben", "ben@example.com", "Dear Uncle Ben,", [])]

    login_admin(client)
    client.get("/")

    # Sample TSV matches streamlined To\tEmail\tCC format with multi-email example
    sample_resp = client.get("/admin/cards/winter-2026/recipients-sample.tsv")
    assert sample_resp.status_code == 200
    assert "text/tab-separated-values" in sample_resp.headers["content-type"]
    sample_lines = sample_resp.text.splitlines()
    assert sample_lines[0] == "To\tEmail\tCC"
    assert "sarah@example.com, tom@example.com" in sample_lines[1]

    # Legacy .csv sample & export routes redirect cleanly to .tsv
    sample_csv_redir = client.get("/admin/cards/winter-2026/recipients-sample.csv", follow_redirects=False)
    assert sample_csv_redir.status_code == 303
    assert sample_csv_redir.headers["location"] == "/admin/cards/winter-2026/recipients-sample.tsv"

    export_csv_redir = client.get("/admin/cards/winter-2026/recipients.csv", follow_redirects=False)
    assert export_csv_redir.status_code == 303
    assert export_csv_redir.headers["location"] == "/admin/cards/winter-2026/recipients.tsv"

    # Upload Google Sheet TSV export (To\tEmail\tCC\tFamily / Side) with per-row comma-separated Email & CC lists
    tsv_bytes = (
        "To\tEmail\tCC\tFamily / Side\n"
        "Aunt Sarah & Uncle Tom\tsarah@example.com, tom@example.com\trsenturia@gmail.com, co@example.com\tPeter\n"
        "Dear Maya,\tmaya@example.com\t\tRachel\n"
        "=EVIL\tevil@example.com\trsenturia@gmail.com\tPeter\n"
    ).encode("utf-8")
    upload_resp = client.post(
        "/admin/cards/winter-2026/recipients",
        files={"tsv_file": ("Holiday Card List.tsv", tsv_bytes, "text/tab-separated-values")},
        follow_redirects=False,
    )
    assert upload_resp.status_code == 303

    recipients = client.app.state.store.list_recipients("winter-2026")
    sarah = next(r for r in recipients if "sarah@example.com" in r.email)
    maya = next(r for r in recipients if r.email == "maya@example.com")
    assert sarah.email == "sarah@example.com, tom@example.com"
    assert sarah.email_list() == ["sarah@example.com", "tom@example.com"]
    assert sarah.to_line == "Aunt Sarah & Uncle Tom"
    assert sarah.cc_emails == ["rsenturia@gmail.com", "co@example.com"]
    assert maya.cc_emails == []
    assert sarah.card_salutation() == "Dear Aunt Sarah & Uncle Tom,"
    assert maya.card_salutation() == "Dear Maya,"

    # Re-uploading an edited TSV with emails in reverse order upserts without duplicates & preserves token/receipts
    client.post("/api/cards/winter-2026/receipt", json={"token": sarah.token, "event": "opened"})
    reupload_tsv = (
        "To\tEmail\tCC\tFamily / Side\n"
        "Sarah & Tom\tTOM@example.com, sarah@example.com\trsenturia@gmail.com, co@example.com\tPeter\n"
    ).encode("utf-8")
    reupload_resp = client.post(
        "/admin/cards/winter-2026/recipients",
        files={"tsv_file": ("Holiday Card List.tsv", reupload_tsv, "text/tab-separated-values")},
        follow_redirects=False,
    )
    assert reupload_resp.status_code == 303
    sarah_matches = [r for r in client.app.state.store.list_recipients("winter-2026") if "sarah@example.com" in r.email]
    assert len(sarah_matches) == 1
    assert sarah_matches[0].token == sarah.token
    assert sarah_matches[0].open_count == 1
    assert sarah_matches[0].to_line == "Sarah & Tom"
    assert sarah_matches[0].email == "TOM@example.com, sarah@example.com"

    # Card page renders the TSV "To" greeting directly without doubling "Dear"
    sarah_page = client.get(f"/c/winter-2026?t={sarah.token}")
    assert "For Sarah &amp; Tom" in sarah_page.text
    assert "Dear Sarah &amp; Tom," in sarah_page.text

    maya_page = client.get(f"/c/winter-2026?t={maya.token}")
    assert "For Maya" in maya_page.text
    assert "Dear Maya," in maya_page.text
    assert "Dear Dear Maya" not in maya_page.text

    # Exported temporary mail-merge TSV uses tab-delimited To\tEmail\tCC\tCard Link schema
    initial_tsv = client.get("/admin/cards/winter-2026/recipients.tsv")
    assert initial_tsv.status_code == 200
    assert "text/tab-separated-values" in initial_tsv.headers["content-type"]
    assert "winter-2026-gmail-mail-merge.tsv" in initial_tsv.headers["content-disposition"]
    initial_rows = list(csv.DictReader(io.StringIO(initial_tsv.text), delimiter="\t"))
    assert list(initial_rows[0].keys()) == ["To", "Email", "CC", "Card Link"]
    sarah_row = next(r for r in initial_rows if "sarah@example.com" in r["Email"])
    assert sarah_row["To"] == "Sarah & Tom"
    assert sarah_row["Email"] == "TOM@example.com, sarah@example.com"
    assert sarah_row["CC"] == "rsenturia@gmail.com, co@example.com"
    assert "/c/winter-2026?t=" in sarah_row["Card Link"]

    maya_row = next(r for r in initial_rows if r["Email"] == "maya@example.com")
    assert maya_row["CC"] == ""

    evil_row = next(r for r in initial_rows if r["Email"] == "evil@example.com")
    assert evil_row["To"].startswith("'")

    # Admin page wires per-recipient TSV To & CC into Gmail compose URLs and personal Gmail Apps Script (no Workspace clutter)
    import html
    admin_html = client.get("/admin?card_slug=winter-2026").text
    unescaped = html.unescape(admin_html)
    assert "to=TOM%40example.com%2C+sarah%40example.com" in admin_html
    assert "cc=rsenturia%40gmail.com%2C+co%40example.com" in admin_html
    assert '<div class="rec-email">To: TOM@example.com, sarah@example.com</div>' in admin_html
    assert '<div class="rec-email">CC: rsenturia@gmail.com, co@example.com</div>' in admin_html
    assert "DEFAULT_CC" not in unescaped
    assert "Workspace" not in admin_html
    assert "copy-merge-template-btn" not in admin_html
    assert "gmail-merge-template-code" not in admin_html
    assert "DRY_RUN_LIMIT = 3" in unescaped
    assert 'if (status && status !== "Drafted") continue;' in unescaped
    assert 'const cc = ccCol !== -1 ? String(row[ccCol] || "").trim() : "";' in unescaped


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
            "subtitle": "ski-trip-2026",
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
            "subtitle": "winter-2026",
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


def test_email_template_edit_validation_and_apps_script_generation(client: TestClient) -> None:
    import html
    from urllib.parse import parse_qs, urlparse

    from app.models import validate_email_template

    # Unit checks on validate_email_template
    assert validate_email_template("Hello {{To}}!", "Hi {{To}},\n\nOpen: {{Card Link}}") is None
    assert validate_email_template("Season's Greetings", "Your card is here: {{Card Link}}") is None
    assert validate_email_template("   ", "Hi {{To}}, {{Card Link}}") is not None
    assert validate_email_template("Line 1\nLine 2", "Hi {{To}}, {{Card Link}}") is not None
    assert validate_email_template("x" * 201, "Hi {{To}}, {{Card Link}}") is not None
    assert validate_email_template("Hi {{Link}}", "Hi {{To}}, {{Card Link}}") is not None
    assert validate_email_template("Hello", "   ") is not None
    assert validate_email_template("Hello", "Hi {{To}}, no link here") is not None
    assert validate_email_template("Hello", "Hi {{Name}}, {{Card Link}}") is not None
    assert validate_email_template("Hello", "x" * 4001 + "{{Card Link}}") is not None
    assert validate_email_template("Hello\x00", "Hi {{To}}, {{Card Link}}") is not None

    client.get("/")  # seed winter-2026

    # Forms across login, card guestbook, and Sender Studio have no placeholder or field-hint text
    for page_url in ("/admin/login", "/c/winter-2026"):
        page_html = client.get(page_url).text
        assert "placeholder=" not in page_html
        assert "field-hint" not in page_html

    # Unauthenticated save redirects to login
    unauth = client.post(
        "/admin/cards/winter-2026/email-template",
        data={
            "email_subject": "Custom Subject",
            "email_body": "Hi {{To}},\n\n{{Card Link}}",
        },
        follow_redirects=False,
    )
    assert unauth.status_code == 303
    assert unauth.headers["location"] == "/admin/login"

    login_admin(client)

    # Default email text in Apps Script is simple and agnostic to occasion or sender
    default_admin_html = client.get("/admin?card_slug=winter-2026").text
    assert "placeholder=" not in default_admin_html
    assert "field-hint" not in default_admin_html
    default_unescaped = html.unescape(default_admin_html)
    assert "function sendCards()" in default_unescaped
    assert "sendHolidayCards" not in default_unescaped
    assert 'const EMAIL_SUBJECT = "You\'ve received a card";' in default_unescaped
    assert (
        'const EMAIL_BODY_TEMPLATE = "Hi {{To}},\\n\\nYou\'ve received a card! Open it here:\\n{{Card Link}}";'
        in default_unescaped
    )
    default_card = client.app.state.store.get_card("winter-2026")
    assert default_card is not None
    assert "holiday" not in default_card.resolved_email_subject().lower()
    assert "holiday" not in default_card.resolved_email_body().lower()
    assert "With warmth" not in default_card.resolved_email_body()
    assert default_card.sender_name not in default_card.resolved_email_subject()
    assert default_card.sender_name not in default_card.resolved_email_body()

    # Invalid submissions redirect with error and do not persist
    for bad_subject, bad_body in [
        ("", "Hi {{To}},\n\n{{Card Link}}"),
        ("Subject with {{Card Link}}", "Hi {{To}},\n\n{{Card Link}}"),
        ("Valid Subject", "Missing the link placeholder entirely"),
        ("Valid Subject", "Hi {{Name}},\n\n{{Card Link}}"),
    ]:
        bad_resp = client.post(
            "/admin/cards/winter-2026/email-template",
            data={"email_subject": bad_subject, "email_body": bad_body},
            follow_redirects=False,
        )
        assert bad_resp.status_code == 303
        assert "error=" in bad_resp.headers["location"]
        assert bad_resp.headers["location"].endswith("#gmail-mail-merge")
        card_state = client.app.state.store.get_card("winter-2026")
        assert card_state is not None
        assert card_state.email_subject == ""
        assert card_state.email_body == ""

    # Valid submission persists custom subject & body (including quotes & newlines)
    custom_subject = 'Happy "Holidays", {{To}}!'
    custom_body = "Dear {{To}},\n\nWe put together a \"special\" card for you:\n{{Card Link}}\n\nCheers!"
    ok_resp = client.post(
        "/admin/cards/winter-2026/email-template",
        data={"email_subject": custom_subject, "email_body": custom_body},
        follow_redirects=False,
    )
    assert ok_resp.status_code == 303
    assert "notice=" in ok_resp.headers["location"]
    assert ok_resp.headers["location"].endswith("#gmail-mail-merge")

    saved_card = client.app.state.store.get_card("winter-2026")
    assert saved_card is not None
    assert saved_card.email_subject == custom_subject
    assert saved_card.email_body == custom_body

    # Admin view populates editable inputs, generated Apps Script, and per-recipient Gmail compose link
    admin_html = client.get("/admin?card_slug=winter-2026").text
    unescaped = html.unescape(admin_html)
    assert 'id="email-template-form"' in admin_html
    assert 'id="merge-email-subject"' in admin_html
    assert 'id="merge-email-body"' in admin_html
    assert 'id="save-email-template-btn"' in admin_html
    assert 'const EMAIL_SUBJECT = "Happy \\"Holidays\\", {{To}}!";' in unescaped
    assert (
        'const EMAIL_BODY_TEMPLATE = "Dear {{To}},\\n\\nWe put together a \\"special\\" card for you:\\n{{Card Link}}\\n\\nCheers!";'
        in unescaped
    )

    # Check Gmail compose URL uses the custom subject and body with {{To}} and {{Card Link}} substituted
    import re

    gmail_links = re.findall(r'href="(https://mail\.google\.com/mail/\?[^"]+)"', admin_html)
    assert gmail_links
    first_qs = parse_qs(urlparse(html.unescape(gmail_links[0])).query)
    assert first_qs["su"][0].startswith('Happy "Holidays", ')
    assert "{{To}}" not in first_qs["su"][0]
    assert "{{Card Link}}" not in first_qs["body"][0]
    assert "/c/winter-2026?t=" in first_qs["body"][0]
    assert 'We put together a "special" card for you:' in first_qs["body"][0]

    # Saving unrelated Card Content edits preserves custom email_subject & email_body
    content_resp = client.post(
        "/admin/cards",
        data={
            "existing_slug": "winter-2026",
            "subtitle": "winter-2026",
            "title": "Warmest Wishes",
            "intro_text": "Open our card!",
            "message": "Updated personal note.",
            "signature": "With love,",
            "sender_name": "The Brandt & Senturia Family",
            "theme": "frost-blue",
            "comments_enabled": "1",
            "allow_photo_download": "1",
        },
        follow_redirects=False,
    )
    assert content_resp.status_code == 303
    after_edit = client.app.state.store.get_card("winter-2026")
    assert after_edit is not None
    assert after_edit.email_subject == custom_subject
    assert after_edit.email_body == custom_body


def test_read_receipts_table_sort_get_params(client: TestClient) -> None:
    login_admin(client)
    client.get("/")  # seed winter-2026 (Alex & Jordan, Grandma Rose)

    # Add Zara so we have three recipients with distinct names and receipt states
    client.post(
        "/admin/cards/winter-2026/recipients",
        data={"recipient_lines": "To\tEmail\nZara\tzara@example.com"},
        follow_redirects=False,
    )
    recs = client.app.state.store.list_recipients("winter-2026")
    zara = next(r for r in recs if r.email == "zara@example.com")
    alex = next(r for r in recs if "alex" in r.name.lower())

    # Mark Zara opened + watched video; leave Alex & Grandma Rose unopened
    client.post("/api/cards/winter-2026/receipt", json={"token": zara.token, "event": "opened"})
    client.post("/api/cards/winter-2026/receipt", json={"token": zara.token, "event": "video_watched"})

    # ?sort=recipient&dir=desc orders Zara -> Grandma Rose -> Alex & Jordan
    desc_page = client.get("/admin?card_slug=winter-2026&sort=recipient&dir=desc").text
    assert 'data-sort-key="recipient"' in desc_page
    assert 'data-sort-dir="desc"' in desc_page
    assert desc_page.index('data-sort-recipient="zara"') < desc_page.index('data-sort-recipient="grandma rose"')
    assert desc_page.index('data-sort-recipient="grandma rose"') < desc_page.index('data-sort-recipient="alex &amp; jordan"')

    # ?sort=recipient&dir=asc orders Alex & Jordan -> Grandma Rose -> Zara
    asc_page = client.get("/admin?card_slug=winter-2026&sort=recipient&dir=asc").text
    assert asc_page.index('data-sort-recipient="alex &amp; jordan"') < asc_page.index('data-sort-recipient="grandma rose"')
    assert asc_page.index('data-sort-recipient="grandma rose"') < asc_page.index('data-sort-recipient="zara"')

    # ?sort=opened (default dir=desc) puts opened Zara first
    opened_desc = client.get("/admin?card_slug=winter-2026&sort=opened").text
    assert 'data-sort-key="opened"' in opened_desc
    assert 'data-sort-dir="desc"' in opened_desc
    assert opened_desc.index('data-sort-recipient="zara"') < opened_desc.index('data-sort-recipient="alex &amp; jordan"')

    # ?sort=opened&dir=asc puts unopened recipients before opened Zara
    opened_asc = client.get("/admin?card_slug=winter-2026&sort=opened&dir=asc").text
    assert opened_asc.index('data-sort-recipient="alex &amp; jordan"') < opened_asc.index('data-sort-recipient="zara"')

    # ?sort=video&dir=desc puts video-watched Zara first
    video_desc = client.get("/admin?card_slug=winter-2026&sort=video&dir=desc").text
    assert video_desc.index('data-sort-recipient="zara"') < video_desc.index('data-sort-recipient="alex &amp; jordan"')

    # Removing a recipient preserves active sort & dir query params on redirect
    del_resp = client.post(
        f"/admin/cards/winter-2026/recipients/{alex.id}/delete",
        data={"sort": "opened", "dir": "desc"},
        follow_redirects=False,
    )
    assert del_resp.status_code == 303
    assert "sort=opened" in del_resp.headers["location"]
    assert "dir=desc" in del_resp.headers["location"]





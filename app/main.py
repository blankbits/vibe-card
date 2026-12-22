from __future__ import annotations

import csv
import hashlib
import io
import json
import mimetypes
import re
import secrets
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import quote, urlencode

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.auth import AdminAuth
from app.config import Settings, load_settings
from app.media import MediaStore, build_media_store
from app.models import (
    Card,
    DEFAULT_DEMO_PHOTO_URL,
    DEFAULT_THEME,
    ReceiptPayload,
    Recipient,
    THEMES,
    is_valid_card_name,
    parse_email_list,
    safe_external_url,
    slugify,
    strip_salutation_prefix,
    validate_email_template,
)
from app.repositories import DataStore, build_data_store
from app.seed import ensure_demo_card

BASE_DIR = Path(__file__).resolve().parent.parent
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}
ALLOWED_VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
RECIPIENT_LINE_RE = re.compile(r"^\s*(.+?)\s*(?:<\s*([^>]+@[^>]+)\s*>)?\s*$")
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

TO_HEADER_ALIASES = {"to", "card to", "card_to", "salutation", "greeting", "to line", "to_line"}
EMAIL_HEADER_ALIASES = {"email", "emails", "e-mail", "email address", "email_address"}
CC_HEADER_ALIASES = {"cc", "cc email", "cc emails", "cc_email", "cc_emails"}
NAME_HEADER_ALIASES = {"name", "full name", "full_name", "recipient"}
FIRST_NAME_ALIASES = {"first name", "first_name", "first"}
LAST_NAME_ALIASES = {"last name", "last_name", "last"}
KNOWN_HEADER_ALIASES = (
    TO_HEADER_ALIASES
    | EMAIL_HEADER_ALIASES
    | CC_HEADER_ALIASES
    | NAME_HEADER_ALIASES
    | FIRST_NAME_ALIASES
    | LAST_NAME_ALIASES
)


def format_timestamp(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%b %d, %Y · %I:%M %p UTC")
    except ValueError:
        return iso_str


def extract_first_name(full_name: str) -> str:
    cleaned = strip_salutation_prefix(full_name)
    if not cleaned:
        return "Friend"
    if " & " in cleaned or " and " in cleaned.lower():
        return cleaned
    return cleaned.split()[0]


def tsv_safe(value: str) -> str:
    cleaned = re.sub(r"[\t\r\n]+", " ", value or "").strip()
    if cleaned and cleaned[0] in CSV_FORMULA_PREFIXES:
        return "'" + cleaned
    return cleaned


csv_safe = tsv_safe
parse_cc_emails = parse_email_list


def _extract_dict_entries(reader: csv.DictReader) -> List[Tuple[str, str, str, List[str]]]:
    entries: List[Tuple[str, str, str, List[str]]] = []
    for row in reader:
        norm = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in row.items()
            if k is not None
        }
        to_val = next((norm[k] for k in TO_HEADER_ALIASES if norm.get(k)), "")
        email_raw = next((norm[k] for k in EMAIL_HEADER_ALIASES if norm.get(k)), "")
        parsed_emails = parse_email_list(email_raw)
        email_val = ", ".join(parsed_emails) if parsed_emails else email_raw
        cc_raw = next((norm[k] for k in CC_HEADER_ALIASES if norm.get(k)), "")
        cc_vals = parse_email_list(cc_raw)
        name_val = next((norm[k] for k in NAME_HEADER_ALIASES if norm.get(k)), "")
        if not name_val:
            first_v = next((norm[k] for k in FIRST_NAME_ALIASES if norm.get(k)), "")
            last_v = next((norm[k] for k in LAST_NAME_ALIASES if norm.get(k)), "")
            name_val = f"{first_v} {last_v}".strip()

        if not name_val and to_val:
            name_val = strip_salutation_prefix(to_val) or to_val
        if not to_val and name_val:
            to_val = name_val
        if name_val or to_val:
            entries.append((name_val or to_val, email_val, to_val or name_val, cc_vals))
    return entries


def parse_recipient_lines(raw_text: str) -> List[Tuple[str, str, str, List[str]]]:
    """Parse user-provided TSV (primary) or CSV/plain lines into (name, email, to_line, cc_emails).

    Supports tab-separated sheets (e.g. ``To\\tEmail\\tCC\\tFamily / Side``) where
    both ``Email`` and ``CC`` accept comma-separated multiple email addresses,
    plus CSV fallback and quick-paste lines.
    """
    cleaned_text = raw_text.lstrip("\ufeff").strip()
    if not cleaned_text:
        return []

    non_empty_lines = [line for line in cleaned_text.splitlines() if line.strip()]
    if not non_empty_lines:
        return []

    first_line = non_empty_lines[0]

    # Primary format: TSV (tab-delimited export or direct copy-paste from Google Sheets)
    if "\t" in first_line:
        first_row = [c.strip().strip('"').lower() for c in next(csv.reader([first_line], delimiter="\t"))]
        has_email_value = any("@" in c for c in first_row)
        if not has_email_value and any(col in KNOWN_HEADER_ALIASES for col in first_row):
            reader = csv.DictReader(io.StringIO("\n".join(non_empty_lines)), delimiter="\t")
            return _extract_dict_entries(reader)

        # Headerless TSV: To<TAB>Email(s)[<TAB>CC(s)]
        entries: List[Tuple[str, str, str, List[str]]] = []
        for line in non_empty_lines:
            cols = [c.strip() for c in next(csv.reader([line], delimiter="\t"))]
            if not cols or not cols[0]:
                continue
            to_val = cols[0]
            name_val = strip_salutation_prefix(to_val) or to_val
            email_raw = cols[1] if len(cols) >= 2 else ""
            parsed_emails = parse_email_list(email_raw)
            email_val = ", ".join(parsed_emails) if parsed_emails else email_raw
            cc_vals = parse_email_list(cols[2]) if len(cols) >= 3 else []
            entries.append((name_val, email_val, to_val, cc_vals))
        return entries

    # Fallback: headered CSV
    if "," in first_line and "<" not in first_line:
        first_row = [c.strip().strip('"').lower() for c in next(csv.reader([first_line]))]
        has_email_value = any("@" in c for c in first_row)
        if not has_email_value and any(col in KNOWN_HEADER_ALIASES for col in first_row):
            reader = csv.DictReader(io.StringIO("\n".join(non_empty_lines)))
            return _extract_dict_entries(reader)

    # Fallback: headerless CSV / quick paste lines
    entries = []
    for line in non_empty_lines:
        if "," in line and "<" not in line:
            cols = [c.strip().strip('"') for c in next(csv.reader([line]))]
            if len(cols) >= 3 and "@" in cols[1] and "@" in cols[2]:
                to_val = cols[0]
                name_val = strip_salutation_prefix(to_val) or to_val
                parsed_emails = parse_email_list(cols[1])
                entries.append(
                    (name_val, ", ".join(parsed_emails) or cols[1], to_val, parse_email_list(cols[2]))
                )
                continue
            if len(cols) >= 3 and "@" in cols[2]:
                col_name, col_to, col_email = cols[0], cols[1], cols[2]
                to_val = col_to or col_name
                name_val = col_name or strip_salutation_prefix(to_val) or to_val
                parsed_emails = parse_email_list(col_email)
                entries.append((name_val, ", ".join(parsed_emails) or col_email, to_val, []))
                continue
            if len(cols) >= 2 and "@" in cols[1]:
                to_val = cols[0]
                name_val = strip_salutation_prefix(to_val) or to_val
                parsed_emails = parse_email_list(cols[1])
                entries.append((name_val, ", ".join(parsed_emails) or cols[1], to_val, []))
                continue

        match = RECIPIENT_LINE_RE.match(line)
        if match:
            raw_to, email_raw = match.group(1).strip(), (match.group(2) or "").strip()
            name_val = strip_salutation_prefix(raw_to) or raw_to
            parsed_emails = parse_email_list(email_raw)
            entries.append((name_val, ", ".join(parsed_emails) or email_raw, raw_to, []))
    return entries


def build_gmail_compose_url(card: Card, recipient: Recipient, personal_url: str) -> str:
    greeting_name = recipient.envelope_label()
    subject = card.resolved_email_subject().replace("{{To}}", greeting_name)
    body = (
        card.resolved_email_body()
        .replace("{{To}}", greeting_name)
        .replace("{{Card Link}}", personal_url)
    )
    params = {
        "view": "cm",
        "fs": "1",
        "to": recipient.formatted_emails(),
        "su": subject,
        "body": body,
    }
    cc_csv = recipient.cc_csv()
    if cc_csv:
        params["cc"] = cc_csv
    return f"https://mail.google.com/mail/?{urlencode(params)}"


def build_apps_script_snippet(card: Card) -> str:
    js_subject = (
        json.dumps(card.resolved_email_subject(), ensure_ascii=False)
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    js_body = (
        json.dumps(card.resolved_email_body(), ensure_ascii=False)
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return (
        "function sendCards() {\n"
        "  // 1) Leave true to preview sample drafts in Gmail; change to false to send.\n"
        "  const DRY_RUN_CREATE_DRAFTS = true;\n"
        "  const DRY_RUN_LIMIT = 3; // Sample drafts to create in dry run (0 = all rows)\n"
        "\n"
        "  // 2) Email subject and body template (supports {{To}} and {{Card Link}}).\n"
        f"  const EMAIL_SUBJECT = {js_subject};\n"
        f"  const EMAIL_BODY_TEMPLATE = {js_body};\n"
        "\n"
        "  const sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();\n"
        "  const rows = sheet.getDataRange().getValues();\n"
        "  const headers = rows[0];\n"
        "  const idx = (name) => headers.indexOf(name);\n"
        '  const emailCol = idx("Email");\n'
        '  const toCol = idx("To");\n'
        '  const linkCol = idx("Card Link");\n'
        '  const ccCol = idx("CC");\n'
        "  if (emailCol === -1 || linkCol === -1) {\n"
        '    throw new Error("Missing Email or Card Link column. Import the TSV with Tab separator.");\n'
        "  }\n"
        '  let sentCol = idx("Email Sent");\n'
        "  if (sentCol === -1) {\n"
        "    sentCol = headers.length;\n"
        '    sheet.getRange(1, sentCol + 1).setValue("Email Sent");\n'
        "  }\n"
        "\n"
        "  let draftedCount = 0;\n"
        "  for (let i = 1; i < rows.length; i++) {\n"
        "    const row = rows[i];\n"
        '    const email = String(row[emailCol] || "").trim();\n'
        '    const toName = toCol !== -1 ? String(row[toCol] || "Friend").trim() : "Friend";\n'
        '    const cardLink = String(row[linkCol] || "").trim();\n'
        '    const cc = ccCol !== -1 ? String(row[ccCol] || "").trim() : "";\n'
        '    const status = String(row[sentCol] || "").trim();\n'
        "    if (!email || !cardLink) continue;\n"
        "\n"
        '    const subject = EMAIL_SUBJECT.split("{{To}}").join(toName);\n'
        '    const body = EMAIL_BODY_TEMPLATE.split("{{To}}").join(toName).split("{{Card Link}}").join(cardLink);\n'
        "    const options = cc ? { cc } : {};\n"
        "    if (DRY_RUN_CREATE_DRAFTS) {\n"
        "      if (status) continue; // Already drafted or sent\n"
        "      GmailApp.createDraft(email, subject, body, options);\n"
        '      sheet.getRange(i + 1, sentCol + 1).setValue("Drafted");\n'
        "      draftedCount++;\n"
        "      if (DRY_RUN_LIMIT > 0 && draftedCount >= DRY_RUN_LIMIT) break;\n"
        "    } else {\n"
        '      if (status && status !== "Drafted") continue; // Already sent\n'
        "      GmailApp.sendEmail(email, subject, body, options);\n"
        '      sheet.getRange(i + 1, sentCol + 1).setValue("Sent " + new Date().toISOString());\n'
        "    }\n"
        "  }\n"
        "}\n"
    )


def parse_range_header(range_header: str, file_size: int, max_chunk: int) -> Optional[Tuple[int, int]]:
    if not range_header.startswith("bytes="):
        return None
    spec = range_header[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        return None
    start_s, end_s = spec.split("-", 1)
    try:
        if start_s == "":
            suffix = int(end_s)
            if suffix <= 0:
                return None
            start = max(0, file_size - suffix)
            end = file_size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else min(file_size - 1, start + max_chunk - 1)
    except ValueError:
        return None
    if start < 0 or start >= file_size:
        return None
    end = min(end, file_size - 1, start + max_chunk - 1)
    if end < start:
        return None
    return start, end


def create_app(
    settings: Optional[Settings] = None,
    store: Optional[DataStore] = None,
    media: Optional[MediaStore] = None,
) -> FastAPI:
    cfg = settings or load_settings()
    data_store = store or build_data_store(cfg)
    media_store = media or build_media_store(cfg)
    auth = AdminAuth(cfg)

    static_dir = BASE_DIR / "static"
    asset_hashes: dict[str, str] = {}

    def asset_url(rel_path: str) -> str:
        clean = rel_path.lstrip("/")
        digest = asset_hashes.get(clean)
        if digest is None:
            target = static_dir / clean
            try:
                digest = hashlib.sha256(target.read_bytes()).hexdigest()[:10]
            except OSError:
                digest = "1"
            asset_hashes[clean] = digest
        return f"/static/{clean}?v={digest}"

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    templates.env.filters["fmt_ts"] = format_timestamp
    templates.env.globals["asset_url"] = asset_url

    application = FastAPI(title="Holiday Greeting", docs_url=None, redoc_url=None)
    application.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    application.state.settings = cfg
    application.state.store = data_store
    application.state.media = media_store
    application.state.auth = auth

    def _base_url(request: Request) -> str:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
        return f"{proto}://{host}"

    @application.get("/healthz")
    def healthz():
        return {"status": "ok", "backend": cfg.storage_backend}

    @application.get("/", response_class=HTMLResponse)
    def home(request: Request):
        featured = ensure_demo_card(data_store)
        cards = data_store.list_cards()
        return templates.TemplateResponse(
            request=request,
            name="home.html",
            context={
                "featured": featured,
                "cards": cards,
                "themes": THEMES,
                "is_admin": auth.is_authenticated(request),
            },
        )

    @application.get("/c/{slug}", response_class=HTMLResponse)
    def view_card(
        request: Request,
        slug: str,
        t: Optional[str] = Query(default=None),
        preview: Optional[str] = Query(default=None),
    ):
        card = data_store.get_card(slug)
        if not card:
            moved = next((c for c in data_store.list_cards() if slug in c.previous_slugs), None)
            if moved:
                params = []
                if t:
                    params.append(f"t={quote(t)}")
                if preview == "1":
                    params.append("preview=1")
                qs = f"?{'&'.join(params)}" if params else ""
                return RedirectResponse(url=f"/c/{quote(moved.slug)}{qs}", status_code=302)
            raise HTTPException(status_code=404, detail="Holiday card not found")
        recipient = data_store.get_recipient_by_token(slug, t) if t else None
        comments = data_store.list_comments(slug) if card.comments_enabled else []
        return templates.TemplateResponse(
            request=request,
            name="card.html",
            context={
                "card": card,
                "recipient": recipient,
                "recipient_token": recipient.token if recipient else "",
                "comments": comments,
                "preview_mode": preview == "1",
                "is_admin": auth.is_authenticated(request),
            },
        )

    @application.post("/api/cards/{slug}/receipt")
    def record_receipt(slug: str, payload: ReceiptPayload):
        card = data_store.get_card(slug)
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")
        updated = data_store.record_receipt(slug, payload.token, payload.event)
        return JSONResponse(
            {
                "ok": True,
                "tracked": updated is not None,
                "event": payload.event,
                "open_count": updated.open_count if updated else 0,
                "video_watch_count": updated.video_watch_count if updated else 0,
            }
        )

    @application.post("/c/{slug}/comments", response_class=HTMLResponse)
    def post_comment(
        request: Request,
        slug: str,
        author_name: str = Form(...),
        body: str = Form(...),
        token: str = Form(default=""),
    ):
        card = data_store.get_card(slug)
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")
        if not card.comments_enabled:
            raise HTTPException(status_code=403, detail="Guestbook comments are disabled for this card")

        clean_author = author_name.strip()
        clean_body = body.strip()
        error_msg = None
        if not clean_author or not clean_body:
            error_msg = "Please include both your name and a short note."
        else:
            recipient = data_store.get_recipient_by_token(slug, token) if token else None
            data_store.add_comment(
                card_slug=slug,
                author_name=clean_author,
                body=clean_body,
                recipient_id=recipient.id if recipient else None,
            )

        if request.headers.get("hx-request"):
            recipient = data_store.get_recipient_by_token(slug, token) if token else None
            return templates.TemplateResponse(
                request=request,
                name="partials/comments.html",
                context={
                    "card": card,
                    "comments": data_store.list_comments(slug),
                    "recipient": recipient,
                    "recipient_token": recipient.token if recipient else "",
                    "comment_error": error_msg,
                    "comment_posted": error_msg is None,
                },
            )

        suffix = f"?t={quote(token)}" if token else ""
        return RedirectResponse(url=f"/c/{slug}{suffix}#guestbook", status_code=303)

    @application.get("/media/{blob_key:path}")
    def serve_media(
        request: Request,
        blob_key: str,
        download: Optional[str] = Query(default=None),
    ):
        meta = media_store.get_metadata(blob_key)
        if not meta:
            raise HTTPException(status_code=404, detail="Media not found")
        file_size, content_type = meta
        range_header = request.headers.get("range")
        headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=3600",
        }
        if download == "1":
            safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(blob_key).name) or "holiday-photo.jpg"
            headers["Content-Disposition"] = f'attachment; filename="{safe_name}"'

        if range_header:
            byte_range = parse_range_header(range_header, file_size, cfg.stream_chunk_bytes)
            if not byte_range:
                return Response(
                    status_code=416,
                    headers={"Content-Range": f"bytes */{file_size}"},
                )
            start, end = byte_range
            chunk = media_store.read_range(blob_key, start, end)
            headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
            headers["Content-Length"] = str(len(chunk))
            return Response(content=chunk, status_code=206, media_type=content_type, headers=headers)

        if file_size > cfg.stream_chunk_bytes and content_type.startswith("video/"):
            end = min(file_size - 1, cfg.stream_chunk_bytes - 1)
            chunk = media_store.read_range(blob_key, 0, end)
            headers["Content-Range"] = f"bytes 0-{end}/{file_size}"
            headers["Content-Length"] = str(len(chunk))
            return Response(content=chunk, status_code=206, media_type=content_type, headers=headers)

        data = media_store.read_range(blob_key, 0, max(0, file_size - 1)) if file_size > 0 else b""
        headers["Content-Length"] = str(len(data))
        return Response(content=data, status_code=200, media_type=content_type, headers=headers)

    # ---------------- Admin Routes ----------------

    @application.get("/admin/login", response_class=HTMLResponse)
    def admin_login_page(request: Request):
        if auth.is_authenticated(request):
            return RedirectResponse(url="/admin", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="admin_login.html",
            context={"error": None, "configured": auth.is_configured()},
        )

    @application.post("/admin/login", response_class=HTMLResponse)
    def admin_login_submit(request: Request, password: str = Form(...)):
        if auth.verify_password(password):
            resp = RedirectResponse(url="/admin", status_code=303)
            auth.set_session_cookie(resp, request)
            return resp
        return templates.TemplateResponse(
            request=request,
            name="admin_login.html",
            status_code=401,
            context={"error": "That passphrase did not match. Please try again.", "configured": auth.is_configured()},
        )

    @application.post("/admin/logout")
    def admin_logout():
        resp = RedirectResponse(url="/", status_code=303)
        auth.clear_session_cookie(resp)
        return resp

    VALID_RECEIPT_SORTS = {"recipient": "asc", "opened": "desc", "video": "desc"}

    def sort_recipients(
        recipients: List[Recipient],
        sort_key: Optional[str],
        sort_dir: Optional[str],
    ) -> Tuple[List[Recipient], Optional[str], Optional[str]]:
        key = (sort_key or "").strip().lower()
        if key not in VALID_RECEIPT_SORTS:
            return recipients, None, None
        direction = (sort_dir or "").strip().lower()
        if direction not in ("asc", "desc"):
            direction = VALID_RECEIPT_SORTS[key]

        ordered = sorted(
            recipients,
            key=lambda r: (r.envelope_label().lower(), r.formatted_emails().lower()),
        )
        if key == "recipient":
            if direction == "desc":
                ordered.reverse()
        elif key == "opened":
            ordered.sort(
                key=lambda r: (1 if r.open_count > 0 else 0, r.last_opened_at or "", r.open_count),
                reverse=(direction == "desc"),
            )
        elif key == "video":
            ordered.sort(
                key=lambda r: (
                    1 if r.video_watch_count > 0 else 0,
                    r.video_watched_at or "",
                    r.video_watch_count,
                ),
                reverse=(direction == "desc"),
            )
        return ordered, key, direction

    @application.get("/admin", response_class=HTMLResponse)
    def admin_dashboard(
        request: Request,
        card_slug: Optional[str] = Query(default=None),
        new: Optional[str] = Query(default=None),
        notice: Optional[str] = Query(default=None),
        error: Optional[str] = Query(default=None),
        sort: Optional[str] = Query(default=None),
        dir: Optional[str] = Query(default=None),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)

        ensure_demo_card(data_store)
        cards = data_store.list_cards()
        creating_new = new == "1"

        active_card: Optional[Card] = None
        if not creating_new:
            if card_slug:
                active_card = data_store.get_card(card_slug)
            if not active_card and cards:
                active_card = cards[0]

        base = _base_url(request)
        recipients = data_store.list_recipients(active_card.slug) if active_card else []
        recipients, receipt_sort, receipt_dir = sort_recipients(recipients, sort, dir)
        recipient_rows = []
        if active_card:
            for r in recipients:
                personal_url = f"{base}/c/{active_card.slug}?t={r.token}"
                recipient_rows.append(
                    {
                        "recipient": r,
                        "personal_url": personal_url,
                        "gmail_url": build_gmail_compose_url(active_card, r, personal_url),
                    }
                )

        comments = data_store.list_comments(active_card.slug) if active_card else []
        stats = {
            "total_recipients": len(recipients),
            "opened_count": sum(1 for r in recipients if r.open_count > 0),
            "video_watched_count": sum(1 for r in recipients if r.video_watch_count > 0),
            "comments_count": len(comments),
        }

        return templates.TemplateResponse(
            request=request,
            name="admin.html",
            context={
                "cards": cards,
                "active_card": active_card,
                "creating_new": creating_new,
                "recipients": recipients,
                "recipient_rows": recipient_rows,
                "receipt_sort": receipt_sort,
                "receipt_dir": receipt_dir,
                "comments": comments,
                "stats": stats,
                "themes": THEMES,
                "base_url": base,
                "apps_script_snippet": build_apps_script_snippet(active_card) if active_card else "",
                "notice": notice,
                "error_notice": error,
                "storage_backend": cfg.storage_backend,
                "gcs_bucket": cfg.gcs_bucket,
                "gcp_project": cfg.gcp_project,
            },
        )

    @application.get("/admin/cards/{slug}/recipients-sample.tsv")
    def admin_sample_recipients_tsv(request: Request, slug: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        sample_cc = "partner@example.com, co-sender@example.com"
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
        writer.writerow(["To", "Email", "CC"])
        writer.writerow(["Aunt Sarah & Uncle Tom", "sarah@example.com, tom@example.com", sample_cc])
        writer.writerow(["Maya", "maya@example.com", sample_cc])
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/tab-separated-values; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="recipients-template.tsv"',
                "Cache-Control": "no-store",
            },
        )

    @application.get("/admin/cards/{slug}/recipients.tsv")
    def admin_export_recipients_tsv(request: Request, slug: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        card = data_store.get_card(slug)
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")

        base = _base_url(request)
        recipients = data_store.list_recipients(slug)
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
        writer.writerow(["To", "Email", "CC", "Card Link"])
        for r in recipients:
            personal_url = f"{base}/c/{slug}?t={r.token}"
            writer.writerow(
                [
                    tsv_safe(r.envelope_label()),
                    tsv_safe(r.formatted_emails()),
                    tsv_safe(r.cc_csv()),
                    personal_url,
                ]
            )

        filename = f"{slug}-gmail-mail-merge.tsv"
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/tab-separated-values; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @application.get("/admin/cards/{slug}/recipients-sample.csv")
    def admin_sample_recipients_csv_redirect(request: Request, slug: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        return RedirectResponse(url=f"/admin/cards/{quote(slug)}/recipients-sample.tsv", status_code=303)

    @application.get("/admin/cards/{slug}/recipients.csv")
    def admin_export_recipients_csv_redirect(request: Request, slug: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        return RedirectResponse(url=f"/admin/cards/{quote(slug)}/recipients.tsv", status_code=303)

    @application.post("/admin/uploads/photo")
    async def admin_upload_photo_immediate(
        request: Request,
        photo_file: UploadFile = File(...),
        card_slug: str = Form(default=""),
    ):
        if not auth.is_authenticated(request):
            return JSONResponse({"ok": False, "error": "Authentication required"}, status_code=401)
        if not photo_file or not photo_file.filename:
            return JSONResponse({"ok": False, "error": "No photo selected"}, status_code=400)

        raw_photo = await photo_file.read()
        if not raw_photo:
            return JSONResponse({"ok": False, "error": "Selected photo file is empty"}, status_code=400)
        if len(raw_photo) > cfg.max_photo_bytes:
            return JSONResponse({"ok": False, "error": "Photo exceeds 10 MB limit"}, status_code=400)

        ctype = photo_file.content_type or mimetypes.guess_type(photo_file.filename)[0] or "image/jpeg"
        if ctype not in ALLOWED_PHOTO_TYPES:
            return JSONResponse(
                {"ok": False, "error": "Unsupported photo format (use JPG, PNG, WebP, GIF, or AVIF)"},
                status_code=400,
            )

        clean_slug = slugify(card_slug) if card_slug.strip() else "drafts"
        ext = Path(photo_file.filename).suffix.lower() or ".jpg"
        if not re.match(r"^\.[a-z0-9]{1,6}$", ext):
            ext = ".jpg"
        new_key = f"cards/{clean_slug}/photo-{secrets.token_hex(6)}{ext}"
        media_store.save(new_key, raw_photo, ctype)

        persisted_to_card = False
        if card_slug.strip():
            existing = data_store.get_card(card_slug.strip())
            if existing:
                old_key = existing.photo_key
                existing.photo_key = new_key
                data_store.upsert_card(existing)
                if old_key and old_key != new_key:
                    media_store.delete(old_key)
                persisted_to_card = True

        return JSONResponse(
            {
                "ok": True,
                "photo_key": new_key,
                "photo_url": f"/media/{new_key}",
                "persisted_to_card": persisted_to_card,
            }
        )

    @application.post("/admin/cards")
    async def admin_save_card(
        request: Request,
        slug: str = Form(default=""),
        existing_slug: str = Form(default=""),
        title: str = Form(...),
        subtitle: str = Form(default="winter-2026"),
        intro_text: str = Form(default=""),
        message: str = Form(...),
        signature: str = Form(default="With love,"),
        sender_name: str = Form(default=""),
        theme: str = Form(default=DEFAULT_THEME),
        comments_enabled: Optional[str] = Form(default=None),
        allow_photo_download: Optional[str] = Form(default=None),
        video_external_url: str = Form(default=""),
        remove_video: Optional[str] = Form(default=None),
        uploaded_photo_key: str = Form(default=""),
        photo_file: Optional[UploadFile] = File(default=None),
        video_file: Optional[UploadFile] = File(default=None),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)

        clean_subtitle = subtitle.strip()
        existing = data_store.get_card(existing_slug.strip()) if existing_slug.strip() else None
        if not is_valid_card_name(clean_subtitle):
            err_msg = quote(
                "Card Name must match the URL format: lowercase letters, numbers, and single hyphens only (e.g. winter-2026, max 48 characters)."
            )
            back_url = (
                f"/admin?card_slug={quote(existing.slug)}&error={err_msg}"
                if existing
                else f"/admin?new=1&error={err_msg}"
            )
            return RedirectResponse(url=back_url, status_code=303)

        if not existing and slug.strip() and not is_valid_card_name(slug.strip()):
            err_msg = quote(
                "URL Slug must use only lowercase letters, numbers, and single hyphens (max 48 characters)."
            )
            return RedirectResponse(url=f"/admin?new=1&error={err_msg}", status_code=303)

        rename_from_slug: Optional[str] = None
        slug_collision_notice: Optional[str] = None

        if existing:
            desired_slug = slugify(clean_subtitle)
            if desired_slug != existing.slug:
                if data_store.get_card(desired_slug) is None:
                    target_slug = desired_slug
                    rename_from_slug = existing.slug
                else:
                    target_slug = existing.slug
                    slug_collision_notice = f"Card saved (URL kept as /c/{existing.slug} because /c/{desired_slug} is already in use)"
            else:
                target_slug = existing.slug
        else:
            target_slug = slugify(slug or clean_subtitle or title)
            existing = data_store.get_card(target_slug)

        chosen_theme = theme if theme in THEMES else DEFAULT_THEME

        photo_key = existing.photo_key if existing else None
        photo_url = existing.photo_url if existing else DEFAULT_DEMO_PHOTO_URL
        video_key = existing.video_key if existing else None
        ext_video = safe_external_url(video_external_url)

        if remove_video == "1":
            if video_key:
                media_store.delete(video_key)
                video_key = None
            ext_video = None

        if photo_file and photo_file.filename:
            raw_photo = await photo_file.read()
            if len(raw_photo) > cfg.max_photo_bytes:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(existing.slug if existing else target_slug)}&notice=Photo+exceeds+10+MB+limit",
                    status_code=303,
                )
            ctype = photo_file.content_type or mimetypes.guess_type(photo_file.filename)[0] or "image/jpeg"
            if ctype not in ALLOWED_PHOTO_TYPES:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(existing.slug if existing else target_slug)}&notice=Unsupported+photo+format",
                    status_code=303,
                )
            ext = Path(photo_file.filename).suffix.lower() or ".jpg"
            new_key = f"cards/{target_slug}/photo-{secrets.token_hex(6)}{ext}"
            media_store.save(new_key, raw_photo, ctype)
            if photo_key and photo_key != new_key:
                media_store.delete(photo_key)
            photo_key = new_key
        elif uploaded_photo_key.strip():
            candidate_key = uploaded_photo_key.strip()
            if candidate_key.startswith("cards/") and media_store.get_metadata(candidate_key):
                if photo_key and photo_key != candidate_key:
                    media_store.delete(photo_key)
                photo_key = candidate_key

        if video_file and video_file.filename:
            raw_video = await video_file.read()
            if len(raw_video) > cfg.max_video_bytes:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(existing.slug if existing else target_slug)}&notice=Video+exceeds+28+MB+limit.+Try+compressing+or+using+an+external+MP4+link.",
                    status_code=303,
                )
            ctype = video_file.content_type or mimetypes.guess_type(video_file.filename)[0] or "video/mp4"
            if ctype not in ALLOWED_VIDEO_TYPES:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(existing.slug if existing else target_slug)}&notice=Unsupported+video+format+(use+MP4,+WebM,+or+MOV)",
                    status_code=303,
                )
            ext = Path(video_file.filename).suffix.lower() or ".mp4"
            new_vkey = f"cards/{target_slug}/video-{secrets.token_hex(6)}{ext}"
            media_store.save(new_vkey, raw_video, ctype)
            if video_key and video_key != new_vkey:
                media_store.delete(video_key)
            video_key = new_vkey

        prev_slugs = list(existing.previous_slugs) if existing else []
        if rename_from_slug and rename_from_slug not in prev_slugs:
            prev_slugs.append(rename_from_slug)
        prev_slugs = [s for s in prev_slugs if s != target_slug]

        card = Card(
            slug=target_slug,
            title=title.strip()[:120] or "Warmest Wishes",
            subtitle=clean_subtitle,
            message=message.strip()[:4000],
            signature=signature.strip()[:80] or "With love,",
            sender_name=sender_name.strip()[:80] or "From Us",
            theme=chosen_theme,
            photo_key=photo_key,
            photo_url=photo_url,
            video_key=video_key,
            video_external_url=ext_video,
            comments_enabled=comments_enabled == "1",
            allow_photo_download=allow_photo_download == "1",
            intro_text=intro_text.strip()[:600],
            email_subject=existing.email_subject if existing else "",
            email_body=existing.email_body if existing else "",
            previous_slugs=prev_slugs,
            created_at=existing.created_at if existing else Card(slug=target_slug, title="", message="").created_at,
        )
        if rename_from_slug:
            data_store.rename_card(rename_from_slug, card)
            notice = quote(f"Card saved (URL updated to /c/{card.slug})")
        else:
            data_store.upsert_card(card)
            notice = quote(slug_collision_notice) if slug_collision_notice else "Card+saved"
        return RedirectResponse(
            url=f"/admin?card_slug={quote(card.slug)}&notice={notice}",
            status_code=303,
        )

    @application.post("/admin/cards/{slug}/email-template")
    def admin_save_email_template(
        request: Request,
        slug: str,
        email_subject: str = Form(default=""),
        email_body: str = Form(default=""),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        card = data_store.get_card(slug)
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")

        error_msg = validate_email_template(email_subject, email_body)
        if error_msg:
            return RedirectResponse(
                url=f"/admin?card_slug={quote(slug)}&error={quote(error_msg)}#gmail-mail-merge",
                status_code=303,
            )

        card.email_subject = email_subject.strip()
        card.email_body = email_body.replace("\r\n", "\n").replace("\r", "\n").strip()
        data_store.upsert_card(card)
        return RedirectResponse(
            url=f"/admin?card_slug={quote(slug)}&notice=Email+template+saved#gmail-mail-merge",
            status_code=303,
        )

    @application.post("/admin/cards/{slug}/recipients")
    async def admin_add_recipients(
        request: Request,
        slug: str,
        recipient_lines: str = Form(default=""),
        tsv_file: Optional[UploadFile] = File(default=None),
        csv_file: Optional[UploadFile] = File(default=None),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        card = data_store.get_card(slug)
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")

        entries: List[Tuple[str, str, str, List[str]]] = []
        uploaded_sheet = tsv_file if (tsv_file and tsv_file.filename) else csv_file
        if uploaded_sheet and uploaded_sheet.filename:
            raw_bytes = await uploaded_sheet.read()
            if len(raw_bytes) > 2 * 1024 * 1024:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(slug)}&notice=Sheet+file+exceeds+2+MB+limit",
                    status_code=303,
                )
            sheet_text = raw_bytes.decode("utf-8-sig", errors="replace")
            entries.extend(parse_recipient_lines(sheet_text))
        if recipient_lines.strip():
            entries.extend(parse_recipient_lines(recipient_lines))

        added, updated = data_store.upsert_recipients(slug, entries)

        if added and updated:
            msg = f"Imported+{added + updated}+recipients+({added}+added,+{updated}+updated)"
        elif updated:
            msg = f"Updated+{updated}+recipient{'s' if updated != 1 else ''}"
        else:
            msg = f"Added+{added}+recipient{'s' if added != 1 else ''}"
        return RedirectResponse(url=f"/admin?card_slug={quote(slug)}&notice={msg}", status_code=303)

    @application.post("/admin/cards/{slug}/recipients/{recipient_id}/delete")
    def admin_delete_recipient(
        request: Request,
        slug: str,
        recipient_id: str,
        sort: str = Form(default=""),
        dir: str = Form(default=""),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        data_store.delete_recipient(slug, recipient_id)
        sort_key = sort.strip().lower()
        sort_dir = dir.strip().lower()
        extra = ""
        if sort_key in VALID_RECEIPT_SORTS:
            resolved_dir = sort_dir if sort_dir in ("asc", "desc") else VALID_RECEIPT_SORTS[sort_key]
            extra = f"&sort={quote(sort_key)}&dir={quote(resolved_dir)}"
        return RedirectResponse(
            url=f"/admin?card_slug={quote(slug)}{extra}&notice=Recipient+removed#read-receipts-panel",
            status_code=303,
        )

    @application.post("/admin/cards/{slug}/comments/{comment_id}/delete")
    def admin_delete_comment(request: Request, slug: str, comment_id: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        data_store.delete_comment(slug, comment_id)
        return RedirectResponse(url=f"/admin?card_slug={quote(slug)}&notice=Comment+deleted", status_code=303)

    return application


app = create_app()

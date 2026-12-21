from __future__ import annotations

import csv
import io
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
    safe_external_url,
    slugify,
)
from app.repositories import DataStore, build_data_store
from app.seed import ensure_demo_card

BASE_DIR = Path(__file__).resolve().parent.parent
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}
ALLOWED_VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
RECIPIENT_LINE_RE = re.compile(r"^\s*(.+?)\s*(?:<\s*([^>\s]+@[^>\s]+)\s*>)?\s*$")
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def format_timestamp(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%b %d, %Y · %I:%M %p UTC")
    except ValueError:
        return iso_str


def extract_first_name(full_name: str) -> str:
    cleaned = full_name.strip()
    if not cleaned:
        return "Friend"
    # Keep coupled salutations intact (e.g. "Alex & Jordan", "Mom and Dad")
    if " & " in cleaned or " and " in cleaned.lower():
        return cleaned
    return cleaned.split()[0]


def csv_safe(value: str) -> str:
    if value and value[0] in CSV_FORMULA_PREFIXES:
        return "'" + value
    return value


def parse_recipient_lines(raw_text: str) -> List[Tuple[str, str]]:
    entries: List[Tuple[str, str]] = []
    for idx, line in enumerate(raw_text.splitlines()):
        line = line.strip()
        if not line:
            continue
        if "," in line and "<" not in line:
            cols = [c.strip().strip('"') for c in next(csv.reader([line]))]
            lower_cols = [c.lower() for c in cols]
            if idx == 0 and any(h in lower_cols for h in ("email", "full name", "first name", "name")):
                if not any("@" in c for c in cols):
                    continue
            if len(cols) >= 3 and "@" in cols[2]:
                full_name = f"{cols[0]} {cols[1]}".strip()
                if full_name:
                    entries.append((full_name, cols[2]))
                    continue
            if len(cols) >= 2 and "@" in cols[1]:
                entries.append((cols[0], cols[1]))
                continue
        match = RECIPIENT_LINE_RE.match(line)
        if match:
            name, email = match.group(1), match.group(2) or ""
            entries.append((name, email))
    return entries


def build_gmail_compose_url(card: Card, recipient: Recipient, personal_url: str) -> str:
    first_name = extract_first_name(recipient.name)
    subject = f"{card.title} — {card.subtitle} ({card.sender_name})"
    body = (
        f"Hi {first_name},\n\n"
        f"We sent you a holiday card! Open your wax-sealed envelope here:\n"
        f"{personal_url}\n\n"
        f"{card.signature}\n"
        f"{card.sender_name}"
    )
    params = {
        "view": "cm",
        "fs": "1",
        "to": recipient.email or "",
        "su": subject,
        "body": body,
    }
    return f"https://mail.google.com/mail/?{urlencode(params)}"


def build_gmail_merge_template(card: Card) -> str:
    return (
        f"Subject: {card.title} — {card.subtitle} ({card.sender_name})\n\n"
        "Hi @First Name,\n\n"
        "We sent you a holiday card! Open your personal envelope here:\n"
        "@Card Link\n\n"
        f"{card.signature}\n"
        f"{card.sender_name}"
    )


def build_apps_script_snippet(card: Card) -> str:
    safe_subject = f"{card.title} — {card.subtitle} ({card.sender_name})".replace('"', '\\"')
    safe_sig = card.signature.replace('"', '\\"')
    safe_sender = card.sender_name.replace('"', '\\"')
    return (
        "function sendHolidayCards() {\n"
        "  const DRY_RUN_CREATE_DRAFTS = true; // Set to false to send immediately\n"
        "  const sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();\n"
        "  const rows = sheet.getDataRange().getValues();\n"
        "  const headers = rows[0];\n"
        "  const idx = (name) => headers.indexOf(name);\n"
        "  let sentCol = idx('Email Sent');\n"
        "  if (sentCol === -1) {\n"
        "    sentCol = headers.length;\n"
        "    sheet.getRange(1, sentCol + 1).setValue('Email Sent');\n"
        "  }\n"
        "  for (let i = 1; i < rows.length; i++) {\n"
        "    const row = rows[i];\n"
        "    const email = String(row[idx('Email')] || '').trim();\n"
        "    const firstName = String(row[idx('First Name')] || 'Friend').trim();\n"
        "    const cardLink = String(row[idx('Card Link')] || '').trim();\n"
        "    if (!email || !cardLink || row[sentCol]) continue;\n"
        f'    const subject = "{safe_subject}";\n'
        "    const body = [\n"
        "      `Hi ${firstName},`,\n"
        "      '',\n"
        "      'We sent you a holiday card! Open your personal envelope here:',\n"
        "      cardLink,\n"
        "      '',\n"
        f'      "{safe_sig}",\n'
        f'      "{safe_sender}"\n'
        "    ].join('\\n');\n"
        "    if (DRY_RUN_CREATE_DRAFTS) {\n"
        "      GmailApp.createDraft(email, subject, body);\n"
        "      sheet.getRange(i + 1, sentCol + 1).setValue('Drafted');\n"
        "    } else {\n"
        "      GmailApp.sendEmail(email, subject, body);\n"
        "      sheet.getRange(i + 1, sentCol + 1).setValue(new Date().toISOString());\n"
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

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    templates.env.filters["fmt_ts"] = format_timestamp

    application = FastAPI(title="Vibe Card", docs_url=None, redoc_url=None)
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
    def serve_media(request: Request, blob_key: str):
        meta = media_store.get_metadata(blob_key)
        if not meta:
            raise HTTPException(status_code=404, detail="Media not found")
        file_size, content_type = meta
        range_header = request.headers.get("range")
        headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=3600",
        }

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

    @application.get("/admin", response_class=HTMLResponse)
    def admin_dashboard(
        request: Request,
        card_slug: Optional[str] = Query(default=None),
        new: Optional[str] = Query(default=None),
        notice: Optional[str] = Query(default=None),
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
                "comments": comments,
                "stats": stats,
                "themes": THEMES,
                "base_url": base,
                "gmail_merge_template": build_gmail_merge_template(active_card) if active_card else "",
                "apps_script_snippet": build_apps_script_snippet(active_card) if active_card else "",
                "notice": notice,
                "storage_backend": cfg.storage_backend,
                "gcs_bucket": cfg.gcs_bucket,
                "gcp_project": cfg.gcp_project,
            },
        )

    @application.get("/admin/cards/{slug}/recipients.csv")
    def admin_export_recipients_csv(request: Request, slug: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        card = data_store.get_card(slug)
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")

        base = _base_url(request)
        recipients = data_store.list_recipients(slug)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "First Name",
                "Full Name",
                "Email",
                "Card Link",
                "Card Title",
                "Sender Name",
                "Opened",
                "Open Count",
                "Video Watched",
            ]
        )
        for r in recipients:
            personal_url = f"{base}/c/{slug}?t={r.token}"
            writer.writerow(
                [
                    csv_safe(extract_first_name(r.name)),
                    csv_safe(r.name),
                    csv_safe(r.email),
                    personal_url,
                    csv_safe(card.title),
                    csv_safe(card.sender_name),
                    "Yes" if r.open_count > 0 else "No",
                    r.open_count,
                    "Yes" if r.video_watch_count > 0 else "No",
                ]
            )

        filename = f"{slug}-gmail-mail-merge.csv"
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @application.post("/admin/cards")
    async def admin_save_card(
        request: Request,
        slug: str = Form(default=""),
        existing_slug: str = Form(default=""),
        title: str = Form(...),
        subtitle: str = Form(default="WINTER 2026"),
        message: str = Form(...),
        signature: str = Form(default="With love,"),
        sender_name: str = Form(default=""),
        theme: str = Form(default=DEFAULT_THEME),
        comments_enabled: Optional[str] = Form(default=None),
        video_external_url: str = Form(default=""),
        remove_video: Optional[str] = Form(default=None),
        photo_file: Optional[UploadFile] = File(default=None),
        video_file: Optional[UploadFile] = File(default=None),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)

        target_slug = slugify(existing_slug or slug or title)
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
                    url=f"/admin?card_slug={quote(target_slug)}&notice=Photo+exceeds+10+MB+limit",
                    status_code=303,
                )
            ctype = photo_file.content_type or mimetypes.guess_type(photo_file.filename)[0] or "image/jpeg"
            if ctype not in ALLOWED_PHOTO_TYPES:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(target_slug)}&notice=Unsupported+photo+format",
                    status_code=303,
                )
            ext = Path(photo_file.filename).suffix.lower() or ".jpg"
            new_key = f"cards/{target_slug}/photo-{secrets.token_hex(6)}{ext}"
            media_store.save(new_key, raw_photo, ctype)
            if photo_key and photo_key != new_key:
                media_store.delete(photo_key)
            photo_key = new_key

        if video_file and video_file.filename:
            raw_video = await video_file.read()
            if len(raw_video) > cfg.max_video_bytes:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(target_slug)}&notice=Video+exceeds+28+MB+limit.+Try+compressing+or+using+an+external+MP4+link.",
                    status_code=303,
                )
            ctype = video_file.content_type or mimetypes.guess_type(video_file.filename)[0] or "video/mp4"
            if ctype not in ALLOWED_VIDEO_TYPES:
                return RedirectResponse(
                    url=f"/admin?card_slug={quote(target_slug)}&notice=Unsupported+video+format+(use+MP4,+WebM,+or+MOV)",
                    status_code=303,
                )
            ext = Path(video_file.filename).suffix.lower() or ".mp4"
            new_vkey = f"cards/{target_slug}/video-{secrets.token_hex(6)}{ext}"
            media_store.save(new_vkey, raw_video, ctype)
            if video_key and video_key != new_vkey:
                media_store.delete(video_key)
            video_key = new_vkey

        card = Card(
            slug=target_slug,
            title=title.strip()[:120] or "Warmest Wishes",
            subtitle=subtitle.strip()[:60] or "WINTER 2026",
            message=message.strip()[:4000],
            signature=signature.strip()[:80] or "With love,",
            sender_name=sender_name.strip()[:80] or "From Us",
            theme=chosen_theme,
            photo_key=photo_key,
            photo_url=photo_url,
            video_key=video_key,
            video_external_url=ext_video,
            comments_enabled=comments_enabled == "1",
            created_at=existing.created_at if existing else Card(slug=target_slug, title="", message="").created_at,
        )
        data_store.upsert_card(card)
        return RedirectResponse(
            url=f"/admin?card_slug={quote(card.slug)}&notice=Card+saved",
            status_code=303,
        )

    @application.post("/admin/cards/{slug}/recipients")
    def admin_add_recipients(
        request: Request,
        slug: str,
        recipient_lines: str = Form(...),
    ):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        if not data_store.get_card(slug):
            raise HTTPException(status_code=404, detail="Card not found")
        entries = parse_recipient_lines(recipient_lines)
        added = data_store.add_recipients(slug, entries)
        msg = f"Added+{len(added)}+recipient{'s' if len(added) != 1 else ''}"
        return RedirectResponse(url=f"/admin?card_slug={quote(slug)}&notice={msg}", status_code=303)

    @application.post("/admin/cards/{slug}/recipients/{recipient_id}/delete")
    def admin_delete_recipient(request: Request, slug: str, recipient_id: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        data_store.delete_recipient(slug, recipient_id)
        return RedirectResponse(url=f"/admin?card_slug={quote(slug)}&notice=Recipient+removed", status_code=303)

    @application.post("/admin/cards/{slug}/comments/{comment_id}/delete")
    def admin_delete_comment(request: Request, slug: str, comment_id: str):
        if not auth.is_authenticated(request):
            return RedirectResponse(url="/admin/login", status_code=303)
        data_store.delete_comment(slug, comment_id)
        return RedirectResponse(url=f"/admin?card_slug={quote(slug)}&notice=Comment+deleted", status_code=303)

    return application


app = create_app()

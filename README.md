# Online Holiday Cards

Personal animated online holiday cards built with **Python (FastAPI + Jinja2 + HTMX)** and hosted on **Google Cloud Run + Firestore + Cloud Storage**.

## Features
- **Snowflake Wax-Sealed Envelope & Heirloom Card:** Interactive wax-sealed envelope opening animation revealing a champagne-gold framed photo with the personal holiday note and optional video message directly below.
- **Seasonal Stationery Themes:** Evergreen & Champagne Gold, Crimson & Ivory, and Winter Twilight, plus subtle toggleable snowfall.
- **Optional Video Message:** Upload an MP4/WebM/MOV video (stored privately in Cloud Storage and streamed with HTTP Range `206` support for mobile scrubbing) or attach an external video URL.
- **Bot-Safe Read Receipts & TSV `To` Greetings:** Upload or paste a recipient TSV (e.g. `To`, `Email`, optional `CC`) where both `Email` and `CC` accept comma-separated multiple addresses to personalize each card's greeting and generate tracked `/c/<slug>?t=<token>` links.
- **Gmail Mail Merge Integration & Shared CCs:** Configure a comma-separated list of CC email addresses attached to every outgoing email, export a Gmail/Google Sheets-ready TSV (`To`, `Email`, `CC`, `Card Link`), copy a `@To` / `@Card Link` Gmail merge template or free Apps Script for personal `@gmail.com` accounts, or click **Gmail** next to any recipient for a pre-filled draft.
- **Shared Guestbook & Moderation:** HTMX-powered commenting right below the opened card, pre-filling recipient names from personalized links, with one-click moderation in `/admin`.

## Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest httpx
uvicorn app.main:app --reload
```

By default locally (`STORAGE_BACKEND=local`), data and uploaded media are saved under `./local_data/` and the default dev admin passphrase is `holiday-dev-password` (override via `ADMIN_PASSWORD`).

## Running Tests

```bash
pytest -v
```

## Production on GCP (Cloud Run + Firestore + GCS)
Set the following runtime configuration on Cloud Run:
- `STORAGE_BACKEND=gcp`
- `GCP_PROJECT=<project-id>`
- `GCS_BUCKET=<private-media-bucket>`
- `ADMIN_PASSWORD` and `SESSION_SECRET` mounted from **Cloud Secret Manager**

from __future__ import annotations

import hmac
from typing import Optional

from fastapi import Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

COOKIE_NAME = "vibe_card_admin"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14  # 14 days


class AdminAuth:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._serializer = URLSafeTimedSerializer(settings.session_secret, salt="vibe-card-admin")

    def is_configured(self) -> bool:
        return bool(self._settings.admin_password)

    def verify_password(self, candidate: str) -> bool:
        if not self._settings.admin_password:
            return False
        return hmac.compare_digest(candidate.strip(), self._settings.admin_password)

    def set_session_cookie(self, response: Response, request: Request) -> None:
        token = self._serializer.dumps({"role": "admin"})
        is_https = (
            self._settings.is_cloud_run
            or request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto") == "https"
        )
        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            max_age=SESSION_MAX_AGE_SECONDS,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )

    def clear_session_cookie(self, response: Response) -> None:
        response.delete_cookie(key=COOKIE_NAME, path="/")

    def is_authenticated(self, request: Request) -> bool:
        raw: Optional[str] = request.cookies.get(COOKIE_NAME)
        if not raw:
            return False
        try:
            data = self._serializer.loads(raw, max_age=SESSION_MAX_AGE_SECONDS)
            return isinstance(data, dict) and data.get("role") == "admin"
        except (BadSignature, SignatureExpired):
            return False

"""HTTP middleware for payload size limits and security headers."""

from __future__ import annotations

from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from config.settings import Settings


class SecurityAndSizeMiddleware(BaseHTTPMiddleware):
    """Enforce maximum request size limits and baseline HTTP security headers."""

    def __init__(self, app, *, settings_provider: Callable[[], Settings]) -> None:
        super().__init__(app)
        self._settings_provider = settings_provider

    async def dispatch(self, request: Request, call_next) -> Response:
        settings = self._settings_provider()
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                size = int(content_length)
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header.", "error_code": "invalid_header"},
                )
            if size > settings.max_api_request_bytes:
                return JSONResponse(
                    status_code=413,
                    content={
                        "detail": f"Request payload exceeds maximum allowed size ({settings.max_api_request_bytes} bytes).",
                        "error_code": "payload_too_large",
                    },
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

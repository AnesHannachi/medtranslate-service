"""
app/core/logging_middleware.py

Request-traceability middleware (cahier des charges §12).

For every incoming request, this middleware logs a single structured line
containing:
    - datetime   — ISO 8601 with timezone
    - request_id — extracted from the JSON body (POST) or "unknown"
    - type       — text | document | structured | profile | other
    - status     — HTTP status code of the response
    - error      — error code from the response body on 4xx/5xx, or "-"
    - duration_ms — wall-clock processing time in milliseconds

**CRITICAL**: No medical content (text, content, file data) is ever logged.
This is an explicit requirement of §12, last line, and §13.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("medtranslate.trace")


# Maps URL path segments to the processing type label used in the trace log.
_PATH_TO_TYPE: dict[str, str] = {
    "text": "text",
    "document": "document",
    "structured": "structured",
    "profile": "profile",
}


def _resolve_processing_type(path: str) -> str:
    """Derive the processing type from the request URL path.

    Looks at the last segment of the path (e.g. ``/api/v1/translate/structured``
    → ``"structured"``).  Falls back to ``"other"`` for health, languages, etc.
    """
    segments = [s for s in path.rstrip("/").split("/") if s]
    if segments:
        last = segments[-1]
        if last in _PATH_TO_TYPE:
            return _PATH_TO_TYPE[last]
    return "other"


async def _extract_request_id(request: Request) -> str:
    """Try to read ``request_id`` from the JSON body without consuming it.

    Returns ``"unknown"`` when:
    - The request is not JSON (e.g. GET, multipart upload).
    - The body is malformed or missing ``request_id``.

    The body bytes are cached on the request via ``_body`` so downstream
    handlers (Pydantic validation, routers) can still read it normally.
    """
    if request.method != "POST":
        return "unknown"

    content_type = request.headers.get("content-type", "")
    if "application/json" not in content_type:
        # For multipart/form-data (document uploads), try to get request_id
        # from the form fields — but don't block on it.
        return "unknown"

    try:
        body = await request.body()
        data = json.loads(body)
        if isinstance(data, dict):
            rid = data.get("request_id")
            if isinstance(rid, str) and rid:
                return rid
    except (json.JSONDecodeError, UnicodeDecodeError, Exception):
        pass

    return "unknown"


class TraceabilityMiddleware(BaseHTTPMiddleware):
    """Starlette middleware that traces every request for auditability.

    See module docstring for the full list of fields logged.
    """

    async def dispatch(
        self, request: Request, call_next: Callable
    ) -> Response:
        # ---- Pre-processing ------------------------------------------------
        request_id = await _extract_request_id(request)
        processing_type = _resolve_processing_type(request.url.path)
        start = time.perf_counter()
        now = datetime.now(timezone.utc).isoformat()

        # ---- Call the actual endpoint --------------------------------------
        try:
            response = await call_next(request)
        except Exception:
            # Log the trace line even on unhandled crashes — the global
            # exception handler in main.py will produce the JSON response.
            duration_ms = int((time.perf_counter() - start) * 1000)
            logger.error(
                "[TRACE] datetime=%s request_id=%s type=%s status=500 "
                "error=UNHANDLED_EXCEPTION duration_ms=%d",
                now,
                request_id,
                processing_type,
                duration_ms,
            )
            raise

        # ---- Post-processing -----------------------------------------------
        duration_ms = int((time.perf_counter() - start) * 1000)
        status = response.status_code
        error_code = "-"

        if status >= 400:
            # Try to extract the error code from the response body.
            # StreamingResponse bodies are consumed once; we read them
            # carefully here.
            try:
                body_parts: list[bytes] = []
                async for chunk in response.body_iterator:  # type: ignore[attr-defined]
                    body_parts.append(chunk if isinstance(chunk, bytes) else chunk.encode())
                body_bytes = b"".join(body_parts)
                data = json.loads(body_bytes)
                if isinstance(data, dict) and isinstance(data.get("error"), dict):
                    error_code = data["error"].get("code", "-")
                    # Also pick up the request_id from the error response
                    # if we didn't manage to extract it from the request body.
                    if request_id == "unknown":
                        rid = data.get("request_id")
                        if isinstance(rid, str) and rid:
                            request_id = rid

                # Re-wrap the consumed body into a new Response so the client
                # still receives it.
                from starlette.responses import Response as StarletteResponse

                response = StarletteResponse(
                    content=body_bytes,
                    status_code=status,
                    headers=dict(response.headers),
                    media_type=response.media_type,
                )
            except Exception:
                # If we can't read the body, just log what we have.
                pass

        log_fn = logger.info if status < 400 else logger.warning
        log_fn(
            "[TRACE] datetime=%s request_id=%s type=%s status=%d error=%s duration_ms=%d",
            now,
            request_id,
            processing_type,
            status,
            error_code,
            duration_ms,
        )

        return response

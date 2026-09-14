"""
app/core/auth.py

API-key authentication dependency (cahier des charges §13).

When ``AUTH_ENABLED=True`` every request that passes through a router
using this dependency must carry a valid ``X-API-Key`` header.  When
``AUTH_ENABLED=False`` (the default for the prototype) the dependency
is a transparent no-op — no header is required, no check is performed.

Usage at the router level::

    from app.core.auth import require_api_key

    router = APIRouter(
        prefix="/api/v1",
        dependencies=[Depends(require_api_key)],
    )

This means all endpoints registered on the router are protected
automatically, without adding ``Depends(...)`` to each endpoint
signature.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader

from app.core.config import Settings, get_settings

# The header name follows the widely-adopted ``X-API-Key`` convention.
# ``auto_error=False`` so WE control the error shape, not FastAPI's
# default 403.
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(
    api_key: str | None = Security(_api_key_header),
    settings: Settings = Depends(get_settings),
) -> None:
    """FastAPI dependency that enforces API-key authentication.

    * ``AUTH_ENABLED=False`` → returns immediately (no-op).
    * ``AUTH_ENABLED=True``  → checks ``X-API-Key`` header against
      ``API_KEY`` env var.  Returns HTTP 401 with the standard error
      envelope on mismatch or missing header.
    """
    if not settings.auth_enabled:
        return

    if not api_key or api_key != settings.api_key:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "request_id": "unknown",
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": "Missing or invalid API key.",
                    "details": None,
                },
            },
        )

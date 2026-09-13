"""
main.py

FastAPI application entry point.

Phase 4 additions:
- Global handler for TranslationServiceError → standard error envelope.
- Catch-all handler for unhandled Exception → safe 500 (no stack trace, §13).
- Sanitized validation_exception_handler → strips field values from Pydantic
  errors to prevent medical content leaking into error responses.
- TraceabilityMiddleware registered for request-level audit logging (§12).
- Removed duplicate structured router (app.routers.structured).
"""

import json
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import TranslationServiceError
from app.core.logging_middleware import TraceabilityMiddleware
from app.routers.translate import router as translate_router
from app.schemas import HealthResponse

# ---------------------------------------------------------------------------
# Logging configuration
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S%z",
)

app = FastAPI()

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
app.add_middleware(TraceabilityMiddleware)


# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------

@app.exception_handler(TranslationServiceError)
async def translation_service_error_handler(
    _: Request, exc: TranslationServiceError
) -> JSONResponse:
    """Map typed domain exceptions to the contract-compliant error envelope.

    Every TranslationServiceError carries its own code, message, status_code,
    and request_id, so this handler just formats the JSON body — no branching
    on exception types required.
    """
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "request_id": exc.request_id,
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            },
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    """Return application errors without FastAPI's default ``detail`` wrapper.

    If the detail is already a dict with an ``error`` key (legacy callers),
    it's passed through. Otherwise, wrap it in the standard error envelope.
    """
    content = exc.detail if isinstance(exc.detail, dict) and "error" in exc.detail else {
        "success": False,
        "request_id": "unknown",
        "error": {"code": "INVALID_INPUT", "message": str(exc.detail), "details": None},
    }
    return JSONResponse(status_code=exc.status_code, content=content)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return request-validation failures in the documented error format.

    Pydantic validation errors may contain the actual field *values* in their
    ``ctx`` or ``input`` entries — which could be medical text. We strip those
    to comply with §13 (no sensitive data in error responses).
    """
    try:
        body = json.loads((await request.body()) or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        body = {}
    request_id = body.get("request_id") if isinstance(body, dict) else None

    # Sanitize: keep the structural error info but remove any field values
    # that might contain medical content.
    sanitized_errors = []
    for err in exc.errors():
        safe_err = {
            "type": err.get("type"),
            "loc": err.get("loc"),
            "msg": err.get("msg"),
        }
        sanitized_errors.append(safe_err)

    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "request_id": request_id if isinstance(request_id, str) and request_id else "unknown",
            "error": {
                "code": "INVALID_INPUT",
                "message": "Request validation failed.",
                "details": {"errors": sanitized_errors},
            },
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Catch-all for truly unexpected errors.

    Returns a safe 500 response that conforms to the error contract (§11)
    without leaking stack traces, internal paths, or medical content (§13).
    The exception is still logged server-side for debugging.
    """
    logger = logging.getLogger("medtranslate.error")
    logger.exception(
        "Unhandled exception: %s (type=%s)",
        type(exc).__name__,
        type(exc).__qualname__,
    )
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "request_id": "unknown",
            "error": {
                "code": "TRANSLATION_ENGINE_ERROR",
                "message": "An internal error occurred.",
                "details": None,
            },
        },
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return {"status": "ok", "version": "1.0.0"}


@app.get("/")
async def root():
    return {"message": "welcome to medtranslate service"}


app.include_router(translate_router)

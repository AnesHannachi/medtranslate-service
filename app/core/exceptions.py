"""
app/core/exceptions.py

Typed domain exceptions for MS2.

Each exception maps 1:1 to an error code from the cahier des charges (§11)
and carries all the information needed by the global exception handler in
main.py to build the contract-compliant error envelope::

    {"success": false, "request_id": "...", "error": {"code": "...", "message": "...", "details": ...}}

Router code raises these directly — no more manual HTTPException + dict
construction scattered across every endpoint.
"""

from __future__ import annotations

from typing import Any


class TranslationServiceError(Exception):
    """Base class for all MS2 domain errors.

    Subclasses set *code* and *status_code*; the global handler in main.py
    reads these to build the JSON error response.
    """

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int = 500,
        request_id: str = "unknown",
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.request_id = request_id
        self.details = details


class UnsupportedLanguageError(TranslationServiceError):
    """HTTP 422 — source or target language is not in the supported list."""

    def __init__(self, message: str, *, request_id: str = "unknown") -> None:
        super().__init__(
            code="UNSUPPORTED_LANGUAGE",
            message=message,
            status_code=422,
            request_id=request_id,
        )


class InvalidInputError(TranslationServiceError):
    """HTTP 400 — malformed or invalid request payload."""

    def __init__(
        self, message: str, *, request_id: str = "unknown", details: Any = None
    ) -> None:
        super().__init__(
            code="INVALID_INPUT",
            message=message,
            status_code=400,
            request_id=request_id,
            details=details,
        )


class TranslationEngineError(TranslationServiceError):
    """HTTP 502 — the translation engine (NLLB) failed internally."""

    def __init__(self, *, request_id: str = "unknown") -> None:
        super().__init__(
            code="TRANSLATION_ENGINE_ERROR",
            message="Translation engine encountered an internal error.",
            status_code=502,
            request_id=request_id,
        )


class TranslationTimeoutError(TranslationServiceError):
    """HTTP 504 — translation exceeded the configured timeout."""

    def __init__(self, timeout_seconds: int | float, *, request_id: str = "unknown") -> None:
        super().__init__(
            code="TRANSLATION_TIMEOUT",
            message=f"Translation timed out after {timeout_seconds}s.",
            status_code=504,
            request_id=request_id,
        )


class EmptyStructuredContentError(TranslationServiceError):
    """HTTP 400 — the ``content`` field in a structured/profile request is empty."""

    def __init__(self, *, request_id: str = "unknown") -> None:
        super().__init__(
            code="EMPTY_STRUCTURED_CONTENT",
            message="The 'content' field must not be an empty object.",
            status_code=400,
            request_id=request_id,
        )

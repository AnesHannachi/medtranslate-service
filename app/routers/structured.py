"""
app/routers/structured.py

HTTP layer for POST /api/v1/translate/structured.

Responsibilities of this module
--------------------------------
* Validate the incoming request via TranslateStructuredRequest (Pydantic).
* Delegate all translation logic to pipeline.translate_structured() — no
  business logic lives here.
* Map service-layer exceptions to the standardised error shape defined in
  API_CONTRACT.md section 8:
      {"success": false, "request_id": "...", "error": {"code": "...", "message": "..."}}
* Measure and report total server-side processing time (processing_time_ms).
* Never log medical content — only request_id, status, and timing.
"""

import logging
import time

from fastapi import APIRouter, HTTPException

from app.schemas import (
    TranslateStructuredRequest,
    TranslateStructuredResponse,
    ErrorResponse,
)
from app.services.pipeline import translate_structured_detailed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["structured"])


@router.post(
    "/translate/structured",
    response_model=TranslateStructuredResponse,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
    },
)
def translate_structured_endpoint(payload: TranslateStructuredRequest):
    """Translate an arbitrarily nested JSON payload while preserving its shape.

    Only string values whose parent key belongs to the medical whitelist
    (e.g. ``diagnosis``, ``treatment``, ``notes``, ``allergies`` …) are sent
    to the translation engine. All other values — names, dates, dosages,
    codes, identifiers — are passed through unchanged.

    See ``app/services/pipeline.py`` for the full whitelist and filtering rules.
    """
    start = time.perf_counter()

    try:
        result = translate_structured_detailed(
            data=payload.content,
            source_lang=payload.source_language,
            target_lang=payload.target_language,
        )
    except ValueError as exc:
        # Raised by translation_service when the language pair is not supported
        # by the NLLB model (e.g. "zz" is not a valid code in LANG_CODE_MAP).
        logger.warning(
            "translate/structured: unsupported language pair — request_id=%s",
            payload.request_id,
        )
        raise HTTPException(
            status_code=422,
            detail={
                "success": False,
                "request_id": payload.request_id,
                "error": {
                    "code": "UNSUPPORTED_LANGUAGE",
                    "message": str(exc),
                    "details": None,
                },
            },
        )
    except Exception as exc:
        # Any unexpected failure from the translation engine (GPU OOM, model
        # corruption, tokeniser error …).  We log the exception type and
        # request_id only — never the payload content.
        logger.error(
            "translate/structured: engine error — request_id=%s type=%s",
            payload.request_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=502,
            detail={
                "success": False,
                "request_id": payload.request_id,
                "error": {
                    "code": "TRANSLATION_ENGINE_ERROR",
                    "message": f"Translation engine failed: {type(exc).__name__}",
                    "details": None,
                },
            },
        )

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    logger.info(
        "translate/structured: ok — request_id=%s skipped=%s fields=%d ms=%d",
        payload.request_id,
        result.translation_skipped,
        result.fields_translated,
        elapsed_ms,
    )

    return TranslateStructuredResponse(
        request_id=payload.request_id,
        data_type=payload.data_type,
        source_language=payload.source_language,
        target_language=payload.target_language,
        confidence=result.confidence,
        source_type="structured",
        matched_glossary_terms=result.matched_glossary_terms,
        translation_skipped=result.translation_skipped,
        processing_time_ms=elapsed_ms,
        content=result.content,
    )

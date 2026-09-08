"""
app/routers/translate.py

HTTP layer only — no business logic. Delegates to services/,
and translates exceptions into the ErrorResponse shape from
API_CONTRACT.md section 8.
"""

import time
from fastapi import APIRouter, HTTPException

from app.schemas import (
    TranslateTextRequest,
    TranslateResponse,
    TranslateStructuredRequest,
    TranslateStructuredResponse,
    TranslateProfileRequest,
    TranslateProfileResponse,
    ErrorResponse,
)
from app.services.glossary_service import protect_terms, restore_terms
from app.services.translation_service import translate
from app.services.nlp_service import detect_language
from app.services.pipeline import translate_structured_detailed

router = APIRouter(prefix="/api/v1", tags=["translate"])


# ---------------------------------------------------------------------------
# Helper: build a contract-compliant error dict
# ---------------------------------------------------------------------------
def _error_detail(request_id: str, code: str, message: str) -> dict:
    """Build the error payload expected by the exception handler."""
    return {
        "success": False,
        "request_id": request_id,
        "error": {"code": code, "message": message, "details": None},
    }


# ---------------------------------------------------------------------------
# POST /translate/text
# ---------------------------------------------------------------------------
@router.post(
    "/translate/text",
    response_model=TranslateResponse,
    response_model_exclude_none=True,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
    },
)
def translate_text_endpoint(payload: TranslateTextRequest):
    start = time.perf_counter()

    source_language = payload.source_language
    source_language_detected = False

    if not source_language:
        detected = detect_language(payload.text)
        if not detected:
            raise HTTPException(
                status_code=400,
                detail=_error_detail(
                    payload.request_id,
                    "INVALID_INPUT",
                    "Could not auto-detect source language.",
                ),
            )
        source_language = detected
        source_language_detected = True

    try:
        translation_skipped = source_language == payload.target_language
        glossary_protection = protect_terms(
            payload.text, source_language, payload.target_language
        )
        if translation_skipped:
            translated_text, confidence = payload.text, 1.0
        else:
            translated_text, confidence = translate(
                text=glossary_protection.masked_text,
                source_lang=source_language,
                target_lang=payload.target_language,
            )
            translated_text = restore_terms(
                translated_text, glossary_protection.replacements
            )
    except ValueError as e:
        raise HTTPException(
            status_code=422,
            detail=_error_detail(
                payload.request_id, "UNSUPPORTED_LANGUAGE", str(e)
            ),
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=_error_detail(
                payload.request_id,
                "TRANSLATION_ENGINE_ERROR",
                f"Translation engine failed: {e}",
            ),
        )

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    return TranslateResponse(
        request_id=payload.request_id,
        data_type=payload.data_type,
        original_text=payload.text,
        translated_text=translated_text,
        source_language=source_language,
        target_language=payload.target_language,
        source_language_detected=source_language_detected,
        confidence=confidence,
        source_type="manual",
        matched_glossary_terms=glossary_protection.matched_terms,
        translation_skipped=translation_skipped,
        processing_time_ms=elapsed_ms,
    )


# ---------------------------------------------------------------------------
# POST /translate/structured (§5)
# ---------------------------------------------------------------------------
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
    start = time.perf_counter()

    # Contract §8: EMPTY_STRUCTURED_CONTENT when content is empty
    if not payload.content:
        raise HTTPException(
            status_code=400,
            detail=_error_detail(
                payload.request_id,
                "EMPTY_STRUCTURED_CONTENT",
                "The 'content' field must not be an empty object.",
            ),
        )

    try:
        result = translate_structured_detailed(
            data=payload.content,
            source_lang=payload.source_language,
            target_lang=payload.target_language,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=422,
            detail=_error_detail(
                payload.request_id, "UNSUPPORTED_LANGUAGE", str(e)
            ),
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=_error_detail(
                payload.request_id,
                "TRANSLATION_ENGINE_ERROR",
                f"Translation engine failed: {e}",
            ),
        )

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    return TranslateStructuredResponse(
        request_id=payload.request_id,
        data_type=payload.data_type,
        source_language=payload.source_language,
        target_language=payload.target_language,
        confidence=result.confidence,
        matched_glossary_terms=result.matched_glossary_terms,
        translation_skipped=result.translation_skipped,
        processing_time_ms=elapsed_ms,
        content=result.content,
    )


# ---------------------------------------------------------------------------
# POST /translate/profile (§6 — QR-code flow, built on translate_structured)
# ---------------------------------------------------------------------------
@router.post(
    "/translate/profile",
    response_model=TranslateProfileResponse,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
    },
)
def translate_profile_endpoint(payload: TranslateProfileRequest):
    start = time.perf_counter()

    # Same validation as /translate/structured
    if not payload.content:
        raise HTTPException(
            status_code=400,
            detail=_error_detail(
                payload.request_id,
                "EMPTY_STRUCTURED_CONTENT",
                "The 'content' field must not be an empty object.",
            ),
        )

    try:
        # Reuse the same pipeline — not a separate fork
        result = translate_structured_detailed(
            data=payload.content,
            source_lang=payload.source_language,
            target_lang=payload.target_language,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=422,
            detail=_error_detail(
                payload.request_id, "UNSUPPORTED_LANGUAGE", str(e)
            ),
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=_error_detail(
                payload.request_id,
                "TRANSLATION_ENGINE_ERROR",
                f"Translation engine failed: {e}",
            ),
        )

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    return TranslateProfileResponse(
        request_id=payload.request_id,
        data_type=payload.data_type,
        profile_id=payload.profile_id,
        source_language=payload.source_language,
        target_language=payload.target_language,
        confidence=result.confidence,
        matched_glossary_terms=result.matched_glossary_terms,
        translation_skipped=result.translation_skipped,
        processing_time_ms=elapsed_ms,
        content=result.content,
    )

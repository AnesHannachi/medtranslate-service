"""
app/routers/translate.py

HTTP layer only — no business logic. Delegates to services/,
and translates exceptions into typed domain errors that the global
handler in main.py formats into the ErrorResponse shape from
API_CONTRACT.md section 8.

Phase 4: replaced all manual HTTPException + dict construction with
typed exceptions from app.core.exceptions. Error messages are sanitized
to never include raw exception strings (which could leak internal details
or medical content).
"""

import time

from fastapi import APIRouter, Depends

from app.schemas import (
    TranslateTextRequest,
    TranslateResponse,
    TranslateStructuredRequest,
    TranslateStructuredResponse,
    TranslateProfileRequest,
    TranslateProfileResponse,
    ErrorResponse,
)
from app.core.auth import require_api_key
from app.core.exceptions import (
    UnsupportedLanguageError,
    TranslationEngineError,
    EmptyStructuredContentError,
    InvalidInputError,
)
from app.services.nlp_service import detect_language
from app.services.pipeline import translate_structured_detailed, translate_text

router = APIRouter(
    prefix="/api/v1",
    tags=["translate"],
    dependencies=[Depends(require_api_key)],
)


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
        504: {"model": ErrorResponse},
    },
)
def translate_text_endpoint(payload: TranslateTextRequest):
    start = time.perf_counter()

    source_language = payload.source_language
    source_language_detected = False

    if not source_language:
        detected = detect_language(payload.text)
        if not detected:
            raise InvalidInputError(
                "Could not auto-detect source language.",
                request_id=payload.request_id,
            )
        source_language = detected
        source_language_detected = True

    try:
        result = translate_text(
            text=payload.text,
            source_lang=source_language,
            target_lang=payload.target_language,
        )
    except ValueError:
        raise UnsupportedLanguageError(
            f"Unsupported language pair: {source_language} -> {payload.target_language}",
            request_id=payload.request_id,
        )
    except UnsupportedLanguageError:
        raise
    except Exception:
        # Never expose raw exception details — they could contain model
        # internals or fragments of medical text (§13).
        raise TranslationEngineError(request_id=payload.request_id)

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    return TranslateResponse(
        request_id=payload.request_id,
        data_type=payload.data_type,
        original_text=payload.text,
        translated_text=result.translated_text,
        source_language=source_language,
        target_language=payload.target_language,
        source_language_detected=source_language_detected,
        confidence=result.confidence,
        source_type="manual",
        matched_glossary_terms=result.matched_glossary_terms,
        translation_skipped=result.translation_skipped,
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
        504: {"model": ErrorResponse},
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

    # Contract §8: EMPTY_STRUCTURED_CONTENT when content is empty
    if not payload.content:
        raise EmptyStructuredContentError(request_id=payload.request_id)

    try:
        result = translate_structured_detailed(
            data=payload.content,
            source_lang=payload.source_language,
            target_lang=payload.target_language,
        )
    except ValueError:
        raise UnsupportedLanguageError(
            f"Unsupported language pair: {payload.source_language} -> {payload.target_language}",
            request_id=payload.request_id,
        )
    except UnsupportedLanguageError:
        raise
    except Exception:
        raise TranslationEngineError(request_id=payload.request_id)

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
        504: {"model": ErrorResponse},
    },
)
def translate_profile_endpoint(payload: TranslateProfileRequest):
    start = time.perf_counter()

    # Same validation as /translate/structured
    if not payload.content:
        raise EmptyStructuredContentError(request_id=payload.request_id)

    try:
        # Reuse the same pipeline — not a separate fork
        result = translate_structured_detailed(
            data=payload.content,
            source_lang=payload.source_language,
            target_lang=payload.target_language,
        )
    except ValueError:
        raise UnsupportedLanguageError(
            f"Unsupported language pair: {payload.source_language} -> {payload.target_language}",
            request_id=payload.request_id,
        )
    except UnsupportedLanguageError:
        raise
    except Exception:
        raise TranslationEngineError(request_id=payload.request_id)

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

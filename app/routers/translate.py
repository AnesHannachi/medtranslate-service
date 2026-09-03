"""
app/routers/translate.py

HTTP layer only — no business logic. Delegates to services/,
and translates exceptions into the ErrorResponse shape from
API_CONTRACT.md section 6.
"""

import time
from fastapi import APIRouter, HTTPException

from app.schemas import TranslateTextRequest, TranslateResponse, ErrorResponse
from app.services.glossary_service import protect_terms, restore_terms
from app.services.translation_service import translate
from app.services.nlp_service import detect_language

router = APIRouter(prefix="/api/v1", tags=["translate"])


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
                detail={
                    "success": False,
                    "request_id": payload.request_id,
                    "error": {
                        "code": "INVALID_INPUT",
                        "message": "Could not auto-detect source language.",
                        "details": None,
                    }
                },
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
                detail={
                    "success": False,
                    "request_id": payload.request_id,
                    "error": {
                    "code": "UNSUPPORTED_LANGUAGE",
                    "message": str(e),
                    "details": None,
                }
            },
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
                detail={
                    "success": False,
                    "request_id": payload.request_id,
                    "error": {
                    "code": "TRANSLATION_ENGINE_ERROR",
                    "message": f"Translation engine failed: {e}",
                    "details": None,
                }
            },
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

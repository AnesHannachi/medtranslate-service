"""
app/routers/translate.py

HTTP layer only — no business logic. Delegates to services/,
and translates exceptions into the ErrorResponse shape from
API_CONTRACT.md section 6.
"""

import time
from fastapi import APIRouter, HTTPException

from app.schemas import TranslateTextRequest, TranslateResponse, ErrorResponse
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

    source_lang = payload.source_lang
    source_lang_detected = False

    if not source_lang:
        detected = detect_language(payload.text)
        if not detected:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "INVALID_INPUT",
                        "message": "Could not auto-detect source language.",
                        "details": None,
                    }
                },
            )
        source_lang = detected
        source_lang_detected = True

    try:
        translated_text, confidence = translate(
            text=payload.text,
            source_lang=source_lang,
            target_lang=payload.target_lang,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=422,
            detail={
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
                "error": {
                    "code": "TRANSLATION_ENGINE_ERROR",
                    "message": f"Translation engine failed: {e}",
                    "details": None,
                }
            },
        )

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    return TranslateResponse(
        original_text=payload.text,
        translated_text=translated_text,
        source_lang=source_lang,
        target_lang=payload.target_lang,
        source_lang_detected=source_lang_detected,
        confidence=confidence,
        source_type="manual",
        matched_glossary_terms=[],  # populated in Phase 3
        processing_time_ms=elapsed_ms,
    )
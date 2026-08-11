"""
app/schemas/translate.py

Pydantic models for /translate/text, /translate/document, /health and /languages.
Direct implementation of API_CONTRACT.md — update the contract first if a field changes.
"""

from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# GET /health
# ---------------------------------------------------------------------------

class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    version: str = Field(..., examples=["1.0.0"])


# ---------------------------------------------------------------------------
# POST /translate/text
# ---------------------------------------------------------------------------

class TranslateTextRequest(BaseModel):
    text: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Raw text to translate. Whitespace-only strings are rejected.",
    )
    source_lang: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=2,
        description="ISO 639-1 code, e.g. 'fr'. If omitted, the service auto-detects it.",
    )
    target_lang: str = Field(
        ...,
        min_length=2,
        max_length=2,
        description="ISO 639-1 code, e.g. 'en'.",
    )


class TranslateResponse(BaseModel):
    original_text: str
    translated_text: str
    source_lang: str
    target_lang: str
    source_lang_detected: bool
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_type: Literal["manual", "ocr"]
    matched_glossary_terms: list[str] = Field(default_factory=list)
    processing_time_ms: int = Field(..., ge=0)

    # Only populated for /translate/document responses (OCR path).
    # Use response_model_exclude_none=True in the router so these are
    # omitted entirely from /translate/text responses, per the contract.
    ocr_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    page_count: Optional[int] = Field(default=None, ge=1)

    model_config = {
        "json_schema_extra": {
            "example": {
                "original_text": "Patient présente une hypertension artérielle.",
                "translated_text": "Patient presents with arterial hypertension.",
                "source_lang": "fr",
                "target_lang": "en",
                "source_lang_detected": False,
                "confidence": 0.94,
                "source_type": "manual",
                "matched_glossary_terms": ["hypertension artérielle"],
                "processing_time_ms": 187,
            }
        }
    }


# ---------------------------------------------------------------------------
# POST /translate/document
# ---------------------------------------------------------------------------
# No request model here on purpose: this endpoint takes multipart/form-data
# (a file + form fields), which FastAPI handles via UploadFile / Form(...)
# parameters directly in the router — not through a BaseModel.
# The response reuses TranslateResponse above, with ocr_confidence and
# page_count populated.


# ---------------------------------------------------------------------------
# GET /languages
# ---------------------------------------------------------------------------

class LanguageItem(BaseModel):
    code: str = Field(..., min_length=2, max_length=2, examples=["fr"])
    name: str = Field(..., examples=["French"])


class LanguagesResponse(BaseModel):
    languages: list[LanguageItem]
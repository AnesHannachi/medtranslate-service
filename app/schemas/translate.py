"""
app/schemas/translate.py

Pydantic models for /translate/text, /translate/document, /health and /languages.
Direct implementation of API_CONTRACT.md — update the contract first if a field changes.
"""

from typing import Literal
from pydantic import BaseModel, Field, field_validator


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
    request_id: str = Field(..., min_length=1, max_length=255)
    data_type: Literal["medical_text"] = "medical_text"
    text: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Raw text to translate. Whitespace-only strings are rejected.",
    )
    source_language: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description="ISO 639-1 code, e.g. 'fr'. If omitted, the service auto-detects it.",
    )
    target_language: str = Field(
        ...,
        min_length=2,
        max_length=2,
        description="ISO 639-1 code, e.g. 'en'.",
    )

    @field_validator("text")
    @classmethod
    def reject_whitespace_only_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text must not be empty or whitespace-only.")
        return value


class TranslateResponse(BaseModel):
    success: Literal[True] = True
    request_id: str
    data_type: str
    original_text: str
    translated_text: str
    source_language: str
    target_language: str
    source_language_detected: bool
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_type: Literal["manual", "ocr", "structured", "profile"]
    matched_glossary_terms: list[str] = Field(default_factory=list)
    translation_skipped: bool = False
    processing_time_ms: int = Field(..., ge=0)

    # Only populated for /translate/document responses (OCR path).
    # Use response_model_exclude_none=True in the router so these are
    # omitted entirely from /translate/text responses, per the contract.
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    page_count: int | None = Field(default=None, ge=1)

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
# POST /translate/structured
# ---------------------------------------------------------------------------

class TranslateStructuredRequest(BaseModel):
    request_id: str = Field(..., min_length=1, max_length=255)
    data_type: Literal["structured"] = "structured"
    source_language: str = Field(
        ...,
        min_length=2,
        max_length=2,
        description="ISO 639-1 code, e.g. 'fr'. Required — auto-detection is not supported for structured payloads.",
    )
    target_language: str = Field(
        ...,
        min_length=2,
        max_length=2,
        description="ISO 639-1 code, e.g. 'en'.",
    )
    content: dict = Field(
        ...,
        description="Any JSON object, any depth. Only string values under recognised medical keys are translated.",
    )

    @field_validator("content")
    @classmethod
    def reject_empty_content(cls, value: dict) -> dict:
        if not value:
            raise ValueError("content must not be empty.")
        return value


class TranslateStructuredResponse(BaseModel):
    success: Literal[True] = True
    request_id: str
    data_type: str
    source_language: str
    target_language: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_type: Literal["structured"] = "structured"
    matched_glossary_terms: list[str] = Field(default_factory=list)
    translation_skipped: bool = False
    processing_time_ms: int = Field(..., ge=0)
    content: dict


# ---------------------------------------------------------------------------
# GET /languages
# ---------------------------------------------------------------------------

class LanguageItem(BaseModel):
    code: str = Field(..., min_length=2, max_length=2, examples=["fr"])
    name: str = Field(..., examples=["French"])


class LanguagesResponse(BaseModel):
    languages: list[LanguageItem]

"""
app/schemas/translate.py

Pydantic models for all /translate/* endpoints, /health and /languages.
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
# POST /translate/document — output_format: "reconstruction" (§4a)
# ---------------------------------------------------------------------------
# MS3-compatible format: a list of {page, type, original, translated} items.
# Activated via output_format="reconstruction" on /translate/document.

class ReconstructionContentItem(BaseModel):
    """A single text block with page/position info for the reconstruction MS."""

    page: int = Field(..., ge=1, description="Page number (1-indexed).")
    type: str = Field(..., description='Block type, e.g. "text".')
    original: str = Field(..., description="Original extracted text.")
    translated: str = Field(..., description="Translated text.")


class DocumentReconstructionResponse(BaseModel):
    """§4a — handed to MS3 without transformation."""

    success: Literal[True] = True
    request_id: str
    data_type: str = "document"
    document_id: str
    source_language: str
    target_language: str
    document_type: str = Field(..., description='e.g. "pdf", "png".')
    translated_content: list[ReconstructionContentItem]
    processing_time_ms: int = Field(..., ge=0)

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "request_id": "REQ-001",
                "data_type": "document",
                "document_id": "DOC-001",
                "source_language": "fr",
                "target_language": "en",
                "document_type": "pdf",
                "translated_content": [
                    {"page": 1, "type": "text", "original": "Diagnostic", "translated": "Diagnosis"},
                    {"page": 1, "type": "text", "original": "Hypertension artérielle", "translated": "Arterial hypertension"},
                ],
                "processing_time_ms": 1240,
            }
        }
    }


# ---------------------------------------------------------------------------
# POST /translate/structured (§5)
# ---------------------------------------------------------------------------

class TranslateStructuredRequest(BaseModel):
    """Arbitrary structured JSON — shape preserved, translatable values translated."""

    request_id: str = Field(..., min_length=1, max_length=255)
    data_type: Literal["structured"] = "structured"
    source_language: str = Field(..., min_length=2, max_length=2)
    target_language: str = Field(..., min_length=2, max_length=2)
    content: dict = Field(
        ...,
        description="Any JSON object, any depth. Non-translatable values are passed through.",
    )


class TranslateStructuredResponse(BaseModel):
    success: Literal[True] = True
    request_id: str
    data_type: str = "structured"
    source_language: str
    target_language: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_type: Literal["structured"] = "structured"
    matched_glossary_terms: list[str] = Field(default_factory=list)
    translation_skipped: bool = False
    processing_time_ms: int = Field(..., ge=0)
    content: dict

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "request_id": "REQ-003",
                "data_type": "structured",
                "source_language": "fr",
                "target_language": "en",
                "confidence": 0.91,
                "source_type": "structured",
                "matched_glossary_terms": ["hypertension"],
                "translation_skipped": False,
                "processing_time_ms": 143,
                "content": {
                    "patient": {
                        "name": "Ahmed",
                        "diagnosis": "Hypertension",
                        "treatment": "Amlodipine",
                    }
                },
            }
        }
    }


# ---------------------------------------------------------------------------
# POST /translate/profile (§6 — QR-code flow)
# ---------------------------------------------------------------------------

class TranslateProfileRequest(BaseModel):
    """Medical profile from a QR-code scan — built on top of /translate/structured."""

    request_id: str = Field(..., min_length=1, max_length=255)
    data_type: Literal["profile"] = "profile"
    profile_id: str = Field(..., min_length=1, max_length=255)
    source_language: str = Field(..., min_length=2, max_length=2)
    target_language: str = Field(..., min_length=2, max_length=2)
    content: dict = Field(
        ...,
        description="Medical profile payload (patient_name, blood_group, allergies, conditions, …).",
    )


class TranslateProfileResponse(BaseModel):
    success: Literal[True] = True
    request_id: str
    data_type: str = "profile"
    profile_id: str
    source_language: str
    target_language: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_type: Literal["profile"] = "profile"
    matched_glossary_terms: list[str] = Field(default_factory=list)
    translation_skipped: bool = False
    processing_time_ms: int = Field(..., ge=0)
    content: dict

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "request_id": "REQ-QR-001",
                "data_type": "profile",
                "profile_id": "PROFILE-001",
                "source_language": "fr",
                "target_language": "en",
                "confidence": 0.92,
                "source_type": "profile",
                "matched_glossary_terms": ["hypertension artérielle", "allergie à la pénicilline"],
                "translation_skipped": False,
                "processing_time_ms": 143,
                "content": {
                    "patient_name": "Mohamed Ben Ali",
                    "blood_group": "O+",
                    "allergies": ["Penicillin allergy"],
                    "conditions": ["Arterial hypertension"],
                },
            }
        }
    }

# ---------------------------------------------------------------------------
# GET /languages
# ---------------------------------------------------------------------------

class LanguageItem(BaseModel):
    code: str = Field(..., min_length=2, max_length=2, examples=["fr"])
    name: str = Field(..., examples=["French"])


class LanguagesResponse(BaseModel):
    languages: list[LanguageItem]

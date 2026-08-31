"""
app/schemas/errors.py

Pydantic models for the standard error response shape used across all endpoints.
Matches the "Error format" section of API_CONTRACT.md exactly.
"""

from typing import Literal, Optional
from pydantic import BaseModel


ErrorCode = Literal[
    "INVALID_INPUT",
    "FILE_TOO_LARGE",
    "UNSUPPORTED_FILE_TYPE",
    "UNSUPPORTED_LANGUAGE",
    "OCR_EXTRACTION_FAILED",
    "TRANSLATION_ENGINE_ERROR",
    "TRANSLATION_TIMEOUT",
    "EMPTY_STRUCTURED_CONTENT",
    "TEXT_NOT_FOUND",
    "DOCUMENT_UNREADABLE",
    "EXTERNAL_SERVICE_UNAVAILABLE",
]


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str
    details: Optional[dict] = None


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    request_id: str
    error: ErrorDetail

    model_config = {
        "json_schema_extra": {
            "example": {
                "error": {
                    "code": "UNSUPPORTED_FILE_TYPE",
                    "message": "File type '.docx' is not supported. Accepted types: png, jpg, jpeg, pdf.",
                    "details": None,
                }
            }
        }
    }

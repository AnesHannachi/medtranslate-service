"""
app/schemas/__init__.py

Re-exports all schema classes so other modules can import from
`app.schemas` directly, e.g. `from app.schemas import TranslateResponse`,
instead of reaching into each submodule individually.
"""

from app.schemas.translate import (
    HealthResponse,
    TranslateTextRequest,
    TranslateResponse,
    TranslateStructuredRequest,
    TranslateStructuredResponse,
    LanguageItem,
    LanguagesResponse,
)
from app.schemas.errors import (
    ErrorCode,
    ErrorDetail,
    ErrorResponse,
)

__all__ = [
    "HealthResponse",
    "TranslateTextRequest",
    "TranslateResponse",
    "TranslateStructuredRequest",
    "TranslateStructuredResponse",
    "LanguageItem",
    "LanguagesResponse",
    "ErrorCode",
    "ErrorDetail",
    "ErrorResponse",
]
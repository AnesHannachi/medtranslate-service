"""
app/services/nlp_service.py

Minimal language detection, used only when source_lang is omitted
from the request. Rami will extend this in Phase 2 with full
normalization (whitespace, casing, encoding).
"""

from langdetect import detect, LangDetectException


def detect_language(text: str) -> str | None:
    """Returns an ISO 639-1 code, or None if detection fails."""
    try:
        return detect(text)
    except LangDetectException:
        return None
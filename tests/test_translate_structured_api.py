"""
tests/test_translate_structured_api.py

HTTP-level tests for POST /api/v1/translate/structured — Phase 3.
Uses TestClient with mocked translation engine (no NLLB download).
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.services.glossary_service import GlossaryProtection
from main import app

client = TestClient(app)

_ENGINE = "app.services.pipeline._engine_translate"
_PROTECT = "app.services.pipeline.protect_terms"
_RESTORE = "app.services.pipeline.restore_terms"


def _engine_mock(text: str, source_lang: str, target_lang: str):
    return f"[{target_lang}] {text}", 0.9


def _protect_noop(text: str, source_lang: str, target_lang: str):
    return GlossaryProtection(masked_text=text, replacements={}, matched_terms=[])


# ---------------------------------------------------------------------------
# Happy path — cahier §5 example
# ---------------------------------------------------------------------------
@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_structured_happy_path(mock_restore, mock_protect, mock_engine):
    resp = client.post("/api/v1/translate/structured", json={
        "request_id": "REQ-003",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {
            "patient": {
                "name": "Ahmed",
                "diagnosis": "Hypertension",
                "treatment": "Amlodipine",
            }
        },
    })

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["request_id"] == "REQ-003"
    assert body["data_type"] == "structured"
    assert body["source_type"] == "structured"
    assert body["source_language"] == "fr"
    assert body["target_language"] == "en"
    assert body["translation_skipped"] is False
    assert isinstance(body["confidence"], float)
    assert isinstance(body["processing_time_ms"], int)

    # Structure preserved — name translated into object
    content = body["content"]
    assert content["patient"]["name"] == {
        "original": "Ahmed",
        "translated": "[en] Ahmed"
    }
    # Translatable keys translated
    assert content["patient"]["diagnosis"] == "[en] Hypertension"
    assert content["patient"]["treatment"] == "[en] Amlodipine"


# ---------------------------------------------------------------------------
# Empty content → 400 EMPTY_STRUCTURED_CONTENT
# ---------------------------------------------------------------------------
def test_structured_empty_content_returns_400():
    resp = client.post("/api/v1/translate/structured", json={
        "request_id": "REQ-EMPTY",
        "source_language": "fr",
        "target_language": "en",
        "content": {},
    })

    assert resp.status_code == 400
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "EMPTY_STRUCTURED_CONTENT"


# ---------------------------------------------------------------------------
# Same language → translation_skipped: true
# ---------------------------------------------------------------------------
@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_structured_same_language_skipped(mock_restore, mock_protect, mock_engine):
    resp = client.post("/api/v1/translate/structured", json={
        "request_id": "REQ-SKIP",
        "source_language": "fr",
        "target_language": "fr",
        "content": {"diagnosis": "Hypertension"},
    })

    assert resp.status_code == 200
    body = resp.json()
    assert body["translation_skipped"] is True
    assert body["confidence"] == 1.0
    # Content unchanged
    assert body["content"]["diagnosis"] == "Hypertension"
    mock_engine.assert_not_called()


# ---------------------------------------------------------------------------
# Unsupported language → 422 UNSUPPORTED_LANGUAGE
# ---------------------------------------------------------------------------
def test_structured_unsupported_language_returns_422():
    resp = client.post("/api/v1/translate/structured", json={
        "request_id": "REQ-LANG",
        "source_language": "fr",
        "target_language": "xx",
        "content": {"diagnosis": "Hypertension"},
    })

    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "UNSUPPORTED_LANGUAGE"


# ---------------------------------------------------------------------------
# Request ID echoed in response
# ---------------------------------------------------------------------------
@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_structured_request_id_echoed(mock_restore, mock_protect, mock_engine):
    resp = client.post("/api/v1/translate/structured", json={
        "request_id": "TRACE-42",
        "source_language": "fr",
        "target_language": "en",
        "content": {"diagnosis": "Hypertension"},
    })

    assert resp.status_code == 200
    assert resp.json()["request_id"] == "TRACE-42"

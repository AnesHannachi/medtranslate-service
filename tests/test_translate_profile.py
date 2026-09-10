"""
tests/test_translate_profile.py

HTTP-level tests for POST /api/v1/translate/profile — Phase 3.
The profile endpoint is built on top of translate_structured — it must
NOT fork the translation logic.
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
# Happy path — QR-code example from API_CONTRACT §6
# ---------------------------------------------------------------------------
@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_profile_happy_path(mock_restore, mock_protect, mock_engine):
    resp = client.post("/api/v1/translate/profile", json={
        "request_id": "REQ-QR-001",
        "data_type": "profile",
        "profile_id": "PROFILE-001",
        "source_language": "fr",
        "target_language": "en",
        "content": {
            "patient_name": "Mohamed Ben Ali",
            "blood_group": "O+",
            "allergies": ["Allergie à la pénicilline"],
            "conditions": ["Hypertension artérielle"],
        },
    })

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["request_id"] == "REQ-QR-001"
    assert body["data_type"] == "profile"
    assert body["profile_id"] == "PROFILE-001"
    assert body["source_type"] == "profile"
    assert body["source_language"] == "fr"
    assert body["target_language"] == "en"
    assert body["translation_skipped"] is False
    assert isinstance(body["confidence"], float)
    assert isinstance(body["processing_time_ms"], int)

    content = body["content"]
    # patient_name is translated and returned as an object with original and translated
    assert content["patient_name"] == {
        "original": "Mohamed Ben Ali",
        "translated": "[en] Mohamed Ben Ali",
    }
    # blood_group matched by code regex — passed through
    assert content["blood_group"] == "O+"
    # allergies and conditions ARE translatable keys
    assert content["allergies"] == ["[en] Allergie à la pénicilline"]
    assert content["conditions"] == ["[en] Hypertension artérielle"]


# ---------------------------------------------------------------------------
# profile_id echoed in response
# ---------------------------------------------------------------------------
@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_profile_id_echoed(mock_restore, mock_protect, mock_engine):
    resp = client.post("/api/v1/translate/profile", json={
        "request_id": "REQ-QR-002",
        "profile_id": "MY-PROFILE-XYZ",
        "source_language": "fr",
        "target_language": "en",
        "content": {"conditions": ["Diabète"]},
    })

    assert resp.status_code == 200
    body = resp.json()
    assert body["profile_id"] == "MY-PROFILE-XYZ"
    assert body["source_type"] == "profile"


# ---------------------------------------------------------------------------
# Empty content → 400 EMPTY_STRUCTURED_CONTENT (same error as structured)
# ---------------------------------------------------------------------------
def test_profile_empty_content_returns_400():
    resp = client.post("/api/v1/translate/profile", json={
        "request_id": "REQ-QR-EMPTY",
        "profile_id": "PROFILE-002",
        "source_language": "fr",
        "target_language": "en",
        "content": {},
    })

    assert resp.status_code == 400
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "EMPTY_STRUCTURED_CONTENT"


# ---------------------------------------------------------------------------
# Same language → translation_skipped
# ---------------------------------------------------------------------------
@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_profile_same_language_skipped(mock_restore, mock_protect, mock_engine):
    resp = client.post("/api/v1/translate/profile", json={
        "request_id": "REQ-QR-SKIP",
        "profile_id": "PROFILE-003",
        "source_language": "fr",
        "target_language": "fr",
        "content": {"conditions": ["Hypertension artérielle"]},
    })

    assert resp.status_code == 200
    body = resp.json()
    assert body["translation_skipped"] is True
    assert body["confidence"] == 1.0
    assert body["content"]["conditions"] == ["Hypertension artérielle"]
    mock_engine.assert_not_called()


# ---------------------------------------------------------------------------
# Missing profile_id → 422 validation error
# ---------------------------------------------------------------------------
def test_profile_missing_profile_id_returns_422():
    resp = client.post("/api/v1/translate/profile", json={
        "request_id": "REQ-QR-NO-ID",
        "source_language": "fr",
        "target_language": "en",
        "content": {"conditions": ["Hypertension"]},
    })

    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False

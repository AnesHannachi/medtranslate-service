"""
tests/test_structured_endpoint.py

HTTP-level integration tests for POST /api/v1/translate/structured.

These tests use FastAPI's TestClient (backed by httpx) to exercise the full
HTTP stack — schema validation, router, pipeline — without starting a real
server.  The NLLB translation engine is always mocked so tests run fast and
deterministically.

Separation of concerns
-----------------------
* test_translate_structured.py  → unit tests on pipeline.translate_structured()
* test_structured_endpoint.py   → integration tests on the HTTP endpoint

Mocking strategy
-----------------
We patch three functions inside pipeline.py (the module that the router calls):
  - _engine_translate : the actual NLLB call, replaced by a fast deterministic stub
  - protect_terms     : glossary masking, replaced by a no-op so tests don't
                        depend on medical_glossary.json content
  - restore_terms     : glossary unmasking, replaced by a no-op for the same reason

Patching at the pipeline level (not at translation_service level) ensures we
test the real _is_non_translatable() filter and the real recursion logic.
"""

from unittest.mock import patch, MagicMock
import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)

# ---------------------------------------------------------------------------
# Patch targets (all inside pipeline.py, which is what the router calls)
# ---------------------------------------------------------------------------
_ENGINE  = "app.services.pipeline._engine_translate"
_PROTECT = "app.services.pipeline.protect_terms"
_RESTORE = "app.services.pipeline.restore_terms"


# ---------------------------------------------------------------------------
# Shared mock implementations
# ---------------------------------------------------------------------------

def _engine_stub(text: str, source_lang: str, target_lang: str):
    """Fast deterministic translation: wraps text in [target_lang] prefix."""
    return f"[{target_lang}] {text}", 0.9


def _protect_noop(text: str, source_lang: str, target_lang: str):
    """No-op glossary protection — matches nothing so test output is predictable."""
    from app.services.glossary_service import GlossaryProtection
    return GlossaryProtection(masked_text=text, replacements={}, matched_terms=[])


def _restore_noop(text: str, replacements: dict) -> str:
    """No-op glossary restoration."""
    return text


# ---------------------------------------------------------------------------
# Base request payload (reused across tests, modified per test with **spread)
# ---------------------------------------------------------------------------
BASE = {
    "request_id": "REQ-TEST-001",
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
}


# ===========================================================================
# TEST 1 — Cas nominal : exemple exact du cahier des charges
# ===========================================================================
# Vérifie que :
#   • "name" (clé absente de TRANSLATABLE_KEYS) est retourné intact
#   • "diagnosis" et "treatment" (clés dans TRANSLATABLE_KEYS) sont traduits
#   • la structure imbriquée {"patient": {...}} est identique en sortie
#   • le code HTTP est 200 et success = true
# C'est LE cas de référence du cahier des charges (section 7).
# ===========================================================================

@patch(_ENGINE, side_effect=_engine_stub)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_nominal_cahier_des_charges(
    mock_restore, mock_protect, mock_engine
):
    response = client.post("/api/v1/translate/structured", json=BASE)

    assert response.status_code == 200
    body = response.json()

    # Top-level response shape
    assert body["success"] is True
    assert body["source_type"] == "structured"
    assert body["data_type"] == "structured"
    assert body["source_language"] == "fr"
    assert body["target_language"] == "en"
    assert "content" in body

    patient = body["content"]["patient"]

    # "name" is in TRANSLATABLE_KEYS and translated as {original, translated} object
    assert patient["name"] == {
        "original": "Ahmed",
        "translated": "[en] Ahmed",
    }

    # "diagnosis" IS in TRANSLATABLE_KEYS → must be translated
    assert patient["diagnosis"] == "[en] Hypertension", (
        "'diagnosis' must be translated by the engine"
    )

    # "treatment" IS in TRANSLATABLE_KEYS and "Amlodipine" is not a pure dosage
    # (no numeric unit pattern) → must be translated
    assert patient["treatment"] == "[en] Amlodipine", (
        "'treatment' with a plain drug name (no dosage unit) must be translated"
    )

    # Structure is preserved: still nested under "patient"
    assert "patient" in body["content"], (
        "The outer nesting key 'patient' must be preserved unchanged"
    )


# ===========================================================================
# TEST 2 — Imbrication profonde : JSON à 3 niveaux
# ===========================================================================
# Vérifie que _recurse() descend correctement à n'importe quelle profondeur.
# Les clés intermédiaires ("record", "visit", "assessment") ne sont pas dans
# TRANSLATABLE_KEYS → elles sont traversées mais jamais traduites.
# Seule la feuille "diagnosis" au niveau 3 doit être traduite.
# ===========================================================================

@patch(_ENGINE, side_effect=_engine_stub)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_nested_json(
    mock_restore, mock_protect, mock_engine
):
    payload = {
        "request_id": "REQ-TEST-002",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {
            "record": {
                "visit": {
                    "assessment": {
                        "diagnosis": "Pneumonie bilatérale",
                        "patient_id": "PAT-999",
                    }
                }
            }
        },
    }

    response = client.post("/api/v1/translate/structured", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True

    # Navigate to the deepest level
    assessment = body["content"]["record"]["visit"]["assessment"]

    # "diagnosis" at depth 3 must be translated
    assert assessment["diagnosis"] == "[en] Pneumonie bilatérale", (
        "The engine must be called even for values nested 3 levels deep"
    )

    # "patient_id" is NOT in TRANSLATABLE_KEYS → must be unchanged
    assert assessment["patient_id"] == "PAT-999", (
        "'patient_id' is an identifier — it must never be translated "
        "regardless of nesting depth"
    )

    # Intermediate structure keys must be preserved exactly
    assert "record" in body["content"]
    assert "visit" in body["content"]["record"]
    assert "assessment" in body["content"]["record"]["visit"]


# ===========================================================================
# TEST 3 — Liste sous une clé traduisible
# ===========================================================================
# Vérifie que lorsqu'une clé traduisible (ex: "allergies") contient une liste
# de strings, chaque élément est traduit INDIVIDUELLEMENT — pas la liste
# entière comme un seul bloc.
# L'ordre, le type (list) et le nombre d'éléments doivent être préservés.
# ===========================================================================

@patch(_ENGINE, side_effect=_engine_stub)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_list_under_translatable_key(
    mock_restore, mock_protect, mock_engine
):
    payload = {
        "request_id": "REQ-TEST-003",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {
            "allergies": ["Pénicilline", "Aspirine", "Ibuprofène"],
        },
    }

    response = client.post("/api/v1/translate/structured", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True

    allergies = body["content"]["allergies"]

    # Output must still be a list, not a string
    assert isinstance(allergies, list), (
        "A list input must produce a list output — not a concatenated string"
    )

    # Each element must be translated individually
    assert len(allergies) == 3, (
        "The number of elements must be identical before and after translation"
    )
    assert allergies[0] == "[en] Pénicilline", (
        "First element must be translated independently"
    )
    assert allergies[1] == "[en] Aspirine", (
        "Second element must be translated independently"
    )
    assert allergies[2] == "[en] Ibuprofène", (
        "Third element must be translated independently"
    )

    # Engine must have been called exactly 3 times (once per element)
    assert mock_engine.call_count == 3, (
        "The engine must be called once per list element, not once for the whole list"
    )


# ===========================================================================
# TEST 4 — Court-circuit même langue (source == target)
# ===========================================================================
# Vérifie que lorsque source_language == target_language ("fr" == "fr") :
#   • le code HTTP est 200 et success = true
#   • translation_skipped est True
#   • content est retourné strictement identique
#   • le moteur de traduction n'est JAMAIS appelé (call_count == 0)
# ===========================================================================

@patch(_ENGINE, side_effect=_engine_stub)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_same_language_short_circuit(
    mock_restore, mock_protect, mock_engine
):
    payload = {
        "request_id": "REQ-TEST-004",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "fr",
        "content": {
            "patient": {
                "diagnosis": "Hypertension artérielle",
                "notes": "Patient stable",
            }
        },
    }

    response = client.post("/api/v1/translate/structured", json=payload)

    assert response.status_code == 200
    body = response.json()

    assert body["success"] is True
    assert body["translation_skipped"] is True
    assert body["content"] == payload["content"], (
        "When source == target, content must be returned exactly as received"
    )
    assert mock_engine.call_count == 0, (
        "The translation engine must NEVER be called when source == target"
    )


# ===========================================================================
# TEST 5 — Paire de langues non supportée
# ===========================================================================
# Vérifie que lorsqu'une langue non supportée est demandée (ex: "xx") :
#   • l'exception ValueError est capturée et transformée en HTTP 422
#   • le code d'erreur standardisé est UNSUPPORTED_LANGUAGE
#   • request_id est préservé dans l'erreur
# ===========================================================================

@patch(_ENGINE, side_effect=ValueError("Unsupported language pair: fr -> xx"))
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_unsupported_language(
    mock_restore, mock_protect, mock_engine
):
    payload = {
        "request_id": "REQ-TEST-005",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "xx",
        "content": {
            "patient": {
                "diagnosis": "Hypertension",
            }
        },
    }

    response = client.post("/api/v1/translate/structured", json=payload)

    assert response.status_code == 422
    body = response.json()

    assert body["success"] is False
    assert body["request_id"] == "REQ-TEST-005"
    assert body["error"]["code"] == "UNSUPPORTED_LANGUAGE"


# ===========================================================================
# TEST 6 — Validation Pydantic : Payload avec content vide
# ===========================================================================
# Vérifie que l'envoi d'un content vide ({}) est rejeté par Pydantic :
#   • code HTTP 422 (Unprocessable Entity)
#   • success = false
#   • code d'erreur INVALID_INPUT
#   • request_id propagé dans l'erreur
# ===========================================================================

def test_translate_structured_empty_content_rejected():
    payload = {
        "request_id": "REQ-TEST-006",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {},
    }

    response = client.post("/api/v1/translate/structured", json=payload)

    assert response.status_code == 400
    body = response.json()

    assert body["success"] is False
    assert body["request_id"] == "REQ-TEST-006"
    assert body["error"]["code"] == "EMPTY_STRUCTURED_CONTENT"


# ===========================================================================
# TEST 7 — Non-régression : Valeurs protégées (dosages, dates, codes, etc.)
# ===========================================================================
# Vérifie que même placées sous des clés traduisibles ("diagnosis", "treatment"),
# les valeurs suivantes ne sont JAMAIS envoyées au moteur :
#   • dosage : "5 mg", "10 ml"
#   • date : "2024-05-15", "15/05/2024"
#   • code médical : "I10", "J45.0"
#   • token alphanumérique court : "O+", "A-"
# ===========================================================================

@patch(_ENGINE, side_effect=_engine_stub)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_protected_values_not_translated(
    mock_restore, mock_protect, mock_engine
):
    payload = {
        "request_id": "REQ-TEST-007",
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {
            "treatment": "5 mg",
            "diagnosis": "I10",
            "notes": "2024-05-15",
            "observations": "O+",
        },
    }

    response = client.post("/api/v1/translate/structured", json=payload)

    assert response.status_code == 200
    body = response.json()

    # None of these scalar patterns must be sent to the engine
    assert mock_engine.call_count == 0, (
        "Protected patterns (dosage, code, date, blood group) must bypass the engine"
    )
    assert body["content"]["treatment"] == "5 mg"
    assert body["content"]["diagnosis"] == "I10"
    assert body["content"]["notes"] == "2024-05-15"
    assert body["content"]["observations"] == "O+"


# ===========================================================================
# TEST 8 — Propagation fidèle du request_id (succès & échec)
# ===========================================================================
# Vérifie que le request_id est préservé de bout en bout :
#   • En cas de succès 200
#   • En cas d'erreur de validation 422
# ===========================================================================

@patch(_ENGINE, side_effect=_engine_stub)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_request_id_propagation(
    mock_restore, mock_protect, mock_engine
):
    custom_id = "CUSTOM-REQ-987-XYZ"

    # Cas succès
    success_payload = {
        "request_id": custom_id,
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {"diagnosis": "Asthme"},
    }
    res_ok = client.post("/api/v1/translate/structured", json=success_payload)
    assert res_ok.status_code == 200
    assert res_ok.json()["request_id"] == custom_id

    # Cas erreur (content vide)
    err_payload = {
        "request_id": custom_id,
        "data_type": "structured",
        "source_language": "fr",
        "target_language": "en",
        "content": {},
    }
    res_err = client.post("/api/v1/translate/structured", json=err_payload)
    assert res_err.status_code == 400
    assert res_err.json()["request_id"] == custom_id


# ===========================================================================
# TEST 9 — Gestion d'erreur du moteur de traduction (502 Bad Gateway)
# ===========================================================================
# Vérifie que lorsqu'une exception inattendue survient dans le moteur (GPU OOM,
# crash modèle, etc.) :
#   • le code HTTP 502 (Bad Gateway) est renvoyé
#   • le code d'erreur standardisé est TRANSLATION_ENGINE_ERROR
#   • request_id est présent
#   • le contenu médical n'est jamais divulgué dans l'erreur
# ===========================================================================

@patch(_ENGINE, side_effect=RuntimeError("CUDA out of memory in translation engine"))
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=_restore_noop)
def test_translate_structured_engine_error_maps_to_502(
    mock_restore, mock_protect, mock_engine
):
    response = client.post("/api/v1/translate/structured", json=BASE)

    assert response.status_code == 502
    body = response.json()

    assert body["success"] is False
    assert body["request_id"] == BASE["request_id"]
    assert body["error"]["code"] == "TRANSLATION_ENGINE_ERROR"
    assert "Translation engine" in body["error"]["message"]
    # Phase 4: message is now sanitized — must NOT contain the raw exception
    # string (e.g. "CUDA out of memory") to comply with §13.
    assert "CUDA" not in body["error"]["message"]

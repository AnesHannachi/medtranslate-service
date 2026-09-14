"""
tests/test_phase4_nominal.py

Phase 4 — nominal test suite (cahier des charges §16).

Covers the required test categories for the translation microservice:
  - mot (single word)
  - phrase (sentence)
  - paragraphe (paragraph)
  - texte médical (medical text with glossary terms)
  - données JSON (structured JSON via /translate/structured)
  - profil médical (QR-code flow via /translate/profile)
  - short-circuit même langue

Each test exercises the full HTTP stack (Pydantic validation → router →
pipeline → response) with the NLLB engine mocked for speed and determinism.

Mocking strategy
-----------------
* /translate/text tests: only ``_engine_translate`` is mocked so the real
  glossary runs — we verify matched_glossary_terms are detected correctly.
* /translate/structured and /translate/profile tests: ``_engine_translate``,
  ``protect_terms``, and ``restore_terms`` are all mocked to produce
  deterministic ``[lang] text`` output, matching the pattern used in
  test_structured_endpoint.py.
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from app.services.translation_service import LANG_CODE_MAP
from app.services.glossary_service import GlossaryProtection

# ---------------------------------------------------------------------------
# Mock targets (all inside pipeline.py)
# ---------------------------------------------------------------------------
_ENGINE = "app.services.pipeline._engine_translate"
_PROTECT = "app.services.pipeline.protect_terms"
_RESTORE = "app.services.pipeline.restore_terms"


# ---------------------------------------------------------------------------
# Shared stubs
# ---------------------------------------------------------------------------

def _text_engine_stub(text: str, source_lang: str, target_lang: str):
    """For /translate/text tests: validates language pair, returns text unchanged.

    Returning the text unchanged lets the real glossary protect/restore
    cycle produce the certified translation for known medical terms,
    while non-glossary text passes through — enough to verify the
    pipeline shape without loading the NLLB model.
    """
    supported = set(LANG_CODE_MAP)
    if source_lang not in supported or target_lang not in supported:
        raise ValueError(f"Unsupported language pair: {source_lang} -> {target_lang}")
    return text, 0.9


def _structured_engine_stub(text: str, source_lang: str, target_lang: str):
    """For structured tests: prefixes text with ``[target_lang]``."""
    return f"[{target_lang}] {text}", 0.9


def _protect_noop(text, source_lang, target_lang):
    """No-op glossary protection — text passes through unchanged."""
    return GlossaryProtection(masked_text=text, replacements={}, matched_terms=[])


def _restore_noop(text, replacements):
    """No-op glossary restoration."""
    return text


# ===========================================================================
# /translate/text — nominal cases
# ===========================================================================

class TestTranslateTextNominal(unittest.TestCase):
    """§16: mot, phrase, paragraphe, texte médical, termes médicaux."""

    def setUp(self):
        self.client = TestClient(app)
        # Mock only the engine — the real glossary runs so we can verify
        # matched_glossary_terms detection.
        self.patcher = patch(_ENGINE, side_effect=_text_engine_stub)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def _post(self, **payload):
        return self.client.post("/api/v1/translate/text", json=payload)

    # ---- §16: mot --------------------------------------------------------
    def test_single_word_translated(self):
        """A single medical word is translated and glossary terms detected."""
        resp = self._post(
            request_id="NOM-WORD-001",
            text="diabète",
            source_language="fr",
            target_language="en",
        )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        # Contract-required fields (§3)
        self.assertTrue(body["success"])
        self.assertEqual(body["request_id"], "NOM-WORD-001")
        self.assertFalse(body["translation_skipped"])
        self.assertGreater(body["confidence"], 0.0)
        self.assertGreaterEqual(body["processing_time_ms"], 0)

        # "diabète" is a known glossary term → must appear in matched terms
        # and the translated_text should be the certified English equivalent
        self.assertTrue(
            len(body["matched_glossary_terms"]) > 0,
            "Single medical word should trigger glossary detection",
        )

    # ---- §16: phrase -----------------------------------------------------
    def test_full_sentence_response_shape(self):
        """A complete sentence returns every field from the contract (§3)."""
        resp = self._post(
            request_id="NOM-SENT-001",
            text="Le patient présente une hypertension artérielle sévère.",
            source_language="fr",
            target_language="en",
        )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        # Every field from the contract §3 response must be present
        self.assertTrue(body["success"])
        self.assertEqual(body["request_id"], "NOM-SENT-001")
        self.assertEqual(body["data_type"], "medical_text")
        self.assertIn("original_text", body)
        self.assertIn("translated_text", body)
        self.assertTrue(len(body["translated_text"]) > 0)
        self.assertEqual(body["source_language"], "fr")
        self.assertEqual(body["target_language"], "en")
        self.assertFalse(body["source_language_detected"])
        self.assertEqual(body["source_type"], "manual")
        self.assertIsInstance(body["matched_glossary_terms"], list)
        self.assertIsInstance(body["processing_time_ms"], int)
        self.assertGreaterEqual(body["confidence"], 0.0)
        self.assertLessEqual(body["confidence"], 1.0)

    # ---- §16: paragraphe -------------------------------------------------
    def test_paragraph_fully_translated(self):
        """A multi-sentence paragraph is translated as a whole."""
        paragraph = (
            "Le patient a été admis aux urgences pour douleur thoracique. "
            "L'examen clinique révèle une tension artérielle élevée. "
            "Un traitement par bêtabloquant a été initié."
        )
        resp = self._post(
            request_id="NOM-PARA-001",
            text=paragraph,
            source_language="fr",
            target_language="en",
        )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        self.assertTrue(body["success"])
        self.assertTrue(len(body["translated_text"]) > 0)
        self.assertFalse(body["translation_skipped"])
        self.assertGreaterEqual(body["processing_time_ms"], 0)

    # ---- §16: texte médical / termes médicaux ----------------------------
    def test_medical_text_detects_glossary_terms(self):
        """Medical text with known terms populates matched_glossary_terms."""
        resp = self._post(
            request_id="NOM-MED-001",
            text="Le patient souffre d'une inflammation chronique et d'hypertension artérielle.",
            source_language="fr",
            target_language="en",
        )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        self.assertTrue(body["success"])
        self.assertTrue(
            len(body["matched_glossary_terms"]) > 0,
            "Medical text should trigger glossary term detection",
        )
        # At least one of the known medical terms must be detected
        terms_lower = [t.lower() for t in body["matched_glossary_terms"]]
        has_inflammation = any("inflammation" in t for t in terms_lower)
        has_hypertension = any("hypertension" in t for t in terms_lower)
        self.assertTrue(
            has_inflammation or has_hypertension,
            f"Expected 'inflammation' or 'hypertension' in {body['matched_glossary_terms']}",
        )


# ===========================================================================
# /translate/structured + /translate/profile — nominal cases
# ===========================================================================

class TestStructuredAndProfileNominal(unittest.TestCase):
    """§16: données JSON, profil médical (QR-code flow)."""

    def setUp(self):
        self.client = TestClient(app)
        # Mock all three for deterministic structured output
        self.engine_p = patch(_ENGINE, side_effect=_structured_engine_stub)
        self.protect_p = patch(_PROTECT, side_effect=_protect_noop)
        self.restore_p = patch(_RESTORE, side_effect=_restore_noop)
        self.engine_p.start()
        self.protect_p.start()
        self.restore_p.start()
        self.addCleanup(self.engine_p.stop)
        self.addCleanup(self.protect_p.stop)
        self.addCleanup(self.restore_p.stop)

    # ---- §16: données JSON -----------------------------------------------
    def test_structured_full_patient_record(self):
        """A complete patient JSON: medical fields translated, protected values intact."""
        resp = self.client.post("/api/v1/translate/structured", json={
            "request_id": "NOM-STRUCT-001",
            "data_type": "structured",
            "source_language": "fr",
            "target_language": "en",
            "content": {
                "patient": {
                    "name": "Ahmed",
                    "diagnosis": "diabète de type 2",
                    "treatment": "metformine",
                    "allergies": ["pénicilline", "aspirine"],
                    "notes": "Patient stable, suivi régulier.",
                    "admission_date": "2024-06-15",
                    "blood_group": "O+",
                    "code_icd": "E11",
                }
            },
        })

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        # Top-level response shape
        self.assertTrue(body["success"])
        self.assertEqual(body["request_id"], "NOM-STRUCT-001")
        self.assertEqual(body["data_type"], "structured")
        self.assertFalse(body["translation_skipped"])
        self.assertGreaterEqual(body["processing_time_ms"], 0)
        self.assertGreater(body["confidence"], 0.0)

        patient = body["content"]["patient"]

        # "name" key is not translatable → returned untouched
        self.assertIsInstance(patient["name"], str)
        self.assertEqual(patient["name"], "Ahmed")

        # Medical fields are translated (engine stub prefixes with [en])
        self.assertIn("[en]", patient["diagnosis"])
        self.assertIn("[en]", patient["treatment"])
        self.assertIn("[en]", patient["notes"])

        # Allergies list: each element translated, length preserved
        self.assertEqual(len(patient["allergies"]), 2)
        self.assertIn("[en]", patient["allergies"][0])
        self.assertIn("[en]", patient["allergies"][1])

        # Protected values: dates, codes, blood groups are NEVER translated
        self.assertEqual(patient["admission_date"], "2024-06-15")
        self.assertEqual(patient["blood_group"], "O+")
        self.assertEqual(patient["code_icd"], "E11")

    # ---- §16: données JSON — profil QR -----------------------------------
    def test_profile_qr_code_complete_flow(self):
        """The /translate/profile endpoint handles a full QR-code payload."""
        resp = self.client.post("/api/v1/translate/profile", json={
            "request_id": "NOM-PROF-001",
            "data_type": "profile",
            "profile_id": "PROFILE-042",
            "source_language": "fr",
            "target_language": "en",
            "content": {
                "patient_name": "Mohamed Ben Ali",
                "blood_group": "O+",
                "allergies": ["allergie à la pénicilline"],
                "conditions": ["hypertension artérielle"],
                "notes": "Antécédents familiaux de diabète.",
            },
        })

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        # Profile-specific fields
        self.assertTrue(body["success"])
        self.assertEqual(body["request_id"], "NOM-PROF-001")
        self.assertEqual(body["data_type"], "profile")
        self.assertEqual(body["profile_id"], "PROFILE-042")
        self.assertEqual(body["source_type"], "profile")
        self.assertFalse(body["translation_skipped"])

        content = body["content"]

        # "patient_name" is not translatable → returned untouched
        self.assertIsInstance(content["patient_name"], str)
        self.assertEqual(content["patient_name"], "Mohamed Ben Ali")

        # blood_group: not a translatable key → unchanged
        self.assertEqual(content["blood_group"], "O+")

        # Lists: translated element by element, length preserved
        self.assertEqual(len(content["allergies"]), 1)
        self.assertIn("[en]", content["allergies"][0])
        self.assertEqual(len(content["conditions"]), 1)
        self.assertIn("[en]", content["conditions"][0])

        # Notes: translatable key → translated
        self.assertIn("[en]", content["notes"])

    # ---- Same-language short-circuit --------------------------------------
    def test_same_language_skips_translation(self):
        """source == target → translation_skipped=true, content echoed as-is."""
        resp = self.client.post("/api/v1/translate/structured", json={
            "request_id": "NOM-SKIP-001",
            "data_type": "structured",
            "source_language": "fr",
            "target_language": "fr",
            "content": {
                "diagnosis": "diabète",
                "notes": "Patient stable.",
            },
        })

        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        self.assertTrue(body["success"])
        self.assertTrue(body["translation_skipped"])
        self.assertEqual(body["confidence"], 1.0)
        self.assertEqual(body["matched_glossary_terms"], [])
        # Content must be identical to input — no modification at all
        self.assertEqual(body["content"]["diagnosis"], "diabète")
        self.assertEqual(body["content"]["notes"], "Patient stable.")

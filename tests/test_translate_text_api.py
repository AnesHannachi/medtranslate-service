import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from app.services.translation_service import LANG_CODE_MAP


class TranslateTextApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

        def fake_translate(text: str, source_lang: str, target_lang: str) -> tuple[str, float]:
            supported_languages = set(LANG_CODE_MAP)
            if source_lang not in supported_languages or target_lang not in supported_languages:
                raise ValueError(f"Unsupported language pair: {source_lang} -> {target_lang}")
            return text, 0.9
        self.translate_patcher = patch(
            "app.services.pipeline._engine_translate",
            side_effect=fake_translate,
        )
        self.translate_patcher.start()
        self.addCleanup(self.translate_patcher.stop)

    def post_translation(self, **payload: str):
        return self.client.post("/api/v1/translate/text", json=payload)

    def test_english_to_arabic_restores_validated_glossary_term(self) -> None:
        response = self.post_translation(
            request_id="REQ-EN-AR-001",
            text="The patient has a fistula.",
            source_language="en",
            target_language="ar",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("ناسور", response.json()["translated_text"])
        self.assertEqual(response.json()["matched_glossary_terms"], ["fistula"])

    def test_arabic_to_french_restores_validated_glossary_term(self) -> None:
        response = self.post_translation(
            request_id="REQ-AR-FR-001",
            text="مرحبا يا طبيب لدي كيسة",
            source_language="ar",
            target_language="fr",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("kyste", response.json()["translated_text"])
        self.assertEqual(response.json()["matched_glossary_terms"], ["كيسة"])

    def test_french_to_english_detects_glossary_term(self) -> None:
        response = self.post_translation(
            request_id="REQ-FR-EN-001",
            text="Le patient présente une inflammation.",
            source_language="fr",
            target_language="en",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("inflammation", response.json()["translated_text"])
        self.assertEqual(response.json()["matched_glossary_terms"], ["inflammation"])

    def test_spanish_to_english_detects_glossary_term(self) -> None:
        response = self.post_translation(
            request_id="REQ-ES-EN-001",
            text="El paciente tiene diabetes.",
            source_language="es",
            target_language="en",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("diabetes", response.json()["translated_text"])
        self.assertEqual(response.json()["matched_glossary_terms"], ["diabetes"])

    def test_german_to_portuguese_is_accepted(self) -> None:
        response = self.post_translation(
            request_id="REQ-DE-PT-001",
            text="Der Patient hat Diabetes.",
            source_language="de",
            target_language="pt",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source_language"], "de")
        self.assertEqual(response.json()["target_language"], "pt")

    def test_invalid_language_returns_the_contract_error_shape(self) -> None:
        response = self.post_translation(
            request_id="REQ-INVALID-001",
            text="The patient has inflammation.",
            source_language="en",
            target_language="sv",
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["success"], False)
        self.assertEqual(response.json()["request_id"], "REQ-INVALID-001")
        self.assertEqual(response.json()["error"]["code"], "UNSUPPORTED_LANGUAGE")

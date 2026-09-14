"""
tests/test_phase4_edge_cases.py

Phase 4 — edge cases and error handling (cahier des charges §16).

Covers:
- Données tabulaires (liste de dictionnaires)
- Nombres et unités (non traduits)
- Langue non supportée (HTTP 422)
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app

# ---------------------------------------------------------------------------
# Mock targets (all inside pipeline.py)
# ---------------------------------------------------------------------------
_ENGINE = "app.services.pipeline._engine_translate"
_PROTECT = "app.services.pipeline.protect_terms"
_RESTORE = "app.services.pipeline.restore_terms"


def _structured_engine_stub(text: str, source_lang: str, target_lang: str):
    return f"[{target_lang}] {text}", 0.9


def _protect_noop(text, source_lang, target_lang):
    from app.services.glossary_service import GlossaryProtection
    return GlossaryProtection(masked_text=text, replacements={}, matched_terms=[])


def _restore_noop(text, replacements):
    return text


class TestPhase4EdgeCases(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.engine_p = patch(_ENGINE, side_effect=_structured_engine_stub)
        self.protect_p = patch(_PROTECT, side_effect=_protect_noop)
        self.restore_p = patch(_RESTORE, side_effect=_restore_noop)
        self.engine_mock = self.engine_p.start()
        self.protect_p.start()
        self.restore_p.start()
        self.addCleanup(self.engine_p.stop)
        self.addCleanup(self.protect_p.stop)
        self.addCleanup(self.restore_p.stop)

    # ---- §16: Données tabulaires ------------------------------------------
    def test_tabular_data_list_of_dicts(self):
        """Données tabulaires : une liste de dictionnaires est correctement parcourue."""
        resp = self.client.post("/api/v1/translate/structured", json={
            "request_id": "EDGE-TAB-001",
            "data_type": "structured",
            "source_language": "fr",
            "target_language": "en",
            "content": {
                # Liste de dictionnaires sous une clé non traduisible
                "historique_clinique": [
                    {
                        "symptom": "fièvre",         # Clé traduisible
                        "duration": "3 jours"        # Clé non traduisible
                    },
                    {
                        "symptom": "toux sèche",     # Clé traduisible
                        "severity": "légère"         # Clé non traduisible
                    }
                ]
            }
        })
        
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["success"])
        
        data = body["content"]["historique_clinique"]
        self.assertEqual(len(data), 2)
        
        # 'symptom' est une clé traduisible, elle doit être traduite
        self.assertIn("[en]", data[0]["symptom"])
        self.assertIn("[en]", data[1]["symptom"])
        
        # 'duration' et 'severity' ne sont pas dans DEFAULT_TRANSLATABLE_KEYS, elles restent intactes
        self.assertEqual(data[0]["duration"], "3 jours")
        self.assertEqual(data[1]["severity"], "légère")

    # ---- §16: Nombres et unités -------------------------------------------
    def test_numbers_and_units_not_translated(self):
        """Données avec nombres et unités : ne doivent jamais être traduites."""
        resp = self.client.post("/api/v1/translate/structured", json={
            "request_id": "EDGE-NUM-001",
            "data_type": "structured",
            "source_language": "fr",
            "target_language": "en",
            "content": {
                "treatment": "5 mg",          # Dosage simple
                "observations": "10 mg / 5 ml",# Dosage avec slash et deux unités
                "notes": "+2.5",              # Nombre flottant
                "finding": "10 ml",           # Autre unité
                "condition": "texte normal"   # Texte naturel qui DOIT être traduit
            }
        })
        
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["success"])
        
        content = body["content"]
        # Ces valeurs correspondent aux regex de nombres/dosages, elles NE DOIVENT PAS être traduites
        # malgré le fait qu'elles soient sous des clés traduisibles (treatment, notes, etc.)
        self.assertEqual(content["treatment"], "5 mg")
        self.assertEqual(content["observations"], "10 mg / 5 ml")
        self.assertEqual(content["notes"], "+2.5")
        self.assertEqual(content["finding"], "10 ml")
        
        # Le texte naturel sous une clé traduisible doit bien sûr être traduit
        self.assertIn("[en]", content["condition"])

    # ---- §16: Langue non supportée ----------------------------------------
    def test_unsupported_language_returns_422(self):
        """Langue non supportée : doit retourner une erreur 422."""
        # Pour ce test, on a besoin que le mock lève la ValueError du modèle réel
        # quand la langue n'est pas supportée.
        self.engine_mock.side_effect = ValueError("Unsupported language pair: fr -> xx")
        
        resp = self.client.post("/api/v1/translate/structured", json={
            "request_id": "EDGE-LANG-001",
            "data_type": "structured",
            "source_language": "fr",
            "target_language": "xx", # Langue cible invalide
            "content": {
                "notes": "Ceci est un test."
            }
        })
        
        self.assertEqual(resp.status_code, 422)
        body = resp.json()
        
        # Vérification du format de l'enveloppe d'erreur (§8)
        self.assertFalse(body["success"])
        self.assertEqual(body["request_id"], "EDGE-LANG-001")
        self.assertEqual(body["error"]["code"], "UNSUPPORTED_LANGUAGE")
        self.assertIn("Unsupported language pair", body["error"]["message"])

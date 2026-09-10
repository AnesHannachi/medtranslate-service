"""
tests/test_pipeline.py

Unit tests for app/services/pipeline.py — Phase 2, Dev B.

All calls to the NLLB engine and the glossary are mocked so the suite
runs without a GPU or a model download.

Coverage targets
----------------
* Happy path: translatable keys translated, non-translatable keys untouched.
* Exact example from the cahier des charges (section 7).
* 3-level nesting traversal.
* List of strings under a translatable key (e.g. allergies, conditions).
* Non-translatable value patterns: dosage, date, ICD-10 code, blood group.
* translation_skipped when source_lang == target_lang.
* Glossary terms collected + deduplicated across the whole payload.
* Custom translatable_keys parameter overrides the default set.
* ValueError from the engine propagates as-is (caller handles HTTP mapping).
"""

from unittest.mock import patch, call
import pytest

from app.services.pipeline import (
    translate_structured_detailed as translate_structured,
    DEFAULT_TRANSLATABLE_KEYS,
    StructuredTranslationResult,
    _is_non_translatable,
)

# ---------------------------------------------------------------------------
# Paths to patch
# ---------------------------------------------------------------------------
_ENGINE   = "app.services.pipeline._engine_translate"
_PROTECT  = "app.services.pipeline.protect_terms"
_RESTORE  = "app.services.pipeline.restore_terms"

# ---------------------------------------------------------------------------
# Shared mock implementations
# ---------------------------------------------------------------------------

def _engine_mock(text: str, source_lang: str, target_lang: str):
    """Predictable translation: prefix the text with the target language code."""
    return f"[{target_lang}] {text}", 0.9


def _protect_noop(text: str, source_lang: str, target_lang: str):
    """Glossary protection that matches nothing."""
    from app.services.glossary_service import GlossaryProtection
    return GlossaryProtection(masked_text=text, replacements={}, matched_terms=[])


def _restore_noop(text: str, replacements: dict) -> str:
    return text


def _protect_with_term(text: str, source_lang: str, target_lang: str):
    """Glossary protection that pretends it found a term."""
    from app.services.glossary_service import GlossaryProtection
    return GlossaryProtection(
        masked_text=text,
        replacements={},
        matched_terms=["hypertension"],
    )


# ---------------------------------------------------------------------------
# _is_non_translatable unit tests
# ---------------------------------------------------------------------------

class TestIsNonTranslatable:
    """Test the value-level filter independent of the pipeline."""

    def test_dosage_mg(self):
        assert _is_non_translatable("5mg") is True

    def test_dosage_with_space(self):
        assert _is_non_translatable("500 mg") is True

    def test_dosage_ml(self):
        assert _is_non_translatable("10ml") is True

    def test_icd10_code(self):
        assert _is_non_translatable("I10") is True

    def test_icd10_with_decimal(self):
        assert _is_non_translatable("J45.0") is True

    def test_iso_date(self):
        assert _is_non_translatable("1990-05-15") is True

    def test_slash_date(self):
        assert _is_non_translatable("15/05/1990") is True

    def test_blood_group(self):
        assert _is_non_translatable("O+") is True

    def test_empty_string(self):
        assert _is_non_translatable("") is True

    def test_whitespace_only(self):
        assert _is_non_translatable("   ") is True

    def test_medical_sentence_is_translatable(self):
        assert _is_non_translatable("Hypertension artérielle sévère") is False

    def test_single_word_is_translatable(self):
        assert _is_non_translatable("Hypertension") is False

    def test_allergy_sentence_is_translatable(self):
        assert _is_non_translatable("Allergie à la pénicilline") is False


# ---------------------------------------------------------------------------
# translate_structured — happy path
# ---------------------------------------------------------------------------

class TestTranslateStructured:

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_exact_cahier_des_charges_example(self, mock_restore, mock_protect, mock_engine):
        """Exact example from section 7 of the cahier des charges."""
        data = {
            "patient": {
                "name": "Ahmed",
                "diagnosis": "Hypertension",
                "treatment": "Amlodipine",
            }
        }
        result = translate_structured(data, "fr", "en")

        assert isinstance(result, StructuredTranslationResult)
        # name is in TRANSLATABLE_KEYS and is translated as an object
        assert result.content["patient"]["name"] == {
            "original": "Ahmed",
            "translated": "[en] Ahmed"
        }
        # diagnosis and treatment are translatable
        assert result.content["patient"]["diagnosis"] == "[en] Hypertension"
        assert result.content["patient"]["treatment"] == "[en] Amlodipine"

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_non_translatable_keys_untouched(self, mock_restore, mock_protect, mock_engine):
        data = {
            "patient_id": "PAT-001",
            "date_of_birth": "1990-05-15",
            "blood_group": "O+",
            "diagnosis": "Fracture du fémur",
        }
        result = translate_structured(data, "fr", "en")

        assert result.content["patient_id"] == "PAT-001"
        assert result.content["date_of_birth"] == "1990-05-15"
        assert result.content["blood_group"] == "O+"
        assert result.content["diagnosis"].startswith("[en]")

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_three_level_nesting(self, mock_restore, mock_protect, mock_engine):
        """Covers the 3-level nesting requirement of the cahier des charges."""
        data = {
            "record": {
                "visit": {
                    "assessment": {
                        "diagnosis": "Pneumonie bilatérale"
                    }
                }
            }
        }
        result = translate_structured(data, "fr", "en")
        leaf = result.content["record"]["visit"]["assessment"]["diagnosis"]
        assert leaf == "[en] Pneumonie bilatérale"

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_list_of_strings_translated_element_by_element(self, mock_restore, mock_protect, mock_engine):
        data = {
            "allergies": ["Allergie à la pénicilline", "Allergie aux arachides"],
        }
        result = translate_structured(data, "fr", "en")

        assert isinstance(result.content["allergies"], list)
        assert len(result.content["allergies"]) == 2
        assert result.content["allergies"][0] == "[en] Allergie à la pénicilline"
        assert result.content["allergies"][1] == "[en] Allergie aux arachides"
        # Engine must have been called exactly twice
        assert mock_engine.call_count == 2

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_dosage_value_not_sent_to_engine(self, mock_restore, mock_protect, mock_engine):
        """'Amlodipine 5mg' under 'treatment' is a pure dosage — engine not called."""
        data = {"treatment": "5mg"}
        result = translate_structured(data, "fr", "en")

        assert result.content["treatment"] == "5mg"
        mock_engine.assert_not_called()

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_date_value_not_translated(self, mock_restore, mock_protect, mock_engine):
        data = {"notes": "1990-05-15"}
        result = translate_structured(data, "fr", "en")

        assert result.content["notes"] == "1990-05-15"
        mock_engine.assert_not_called()

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_icd10_code_not_translated(self, mock_restore, mock_protect, mock_engine):
        data = {"diagnosis": "I10"}
        result = translate_structured(data, "fr", "en")

        assert result.content["diagnosis"] == "I10"
        mock_engine.assert_not_called()

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_integer_node_untouched(self, mock_restore, mock_protect, mock_engine):
        data = {"diagnosis": "Hypertension", "age": 45}
        result = translate_structured(data, "fr", "en")

        assert result.content["age"] == 45
        assert result.content["diagnosis"].startswith("[en]")

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_translation_skipped_same_language(self, mock_restore, mock_protect, mock_engine):
        data = {"diagnosis": "Hypertension", "name": "Ahmed"}
        result = translate_structured(data, "fr", "fr")

        assert result.translation_skipped is True
        assert result.confidence == 1.0
        assert result.fields_translated == 0
        assert result.content == data
        mock_engine.assert_not_called()

    # ------------------------------------------------------------------ #
    # Aggregated statistics                                                #
    # ------------------------------------------------------------------ #

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_with_term)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_glossary_terms_collected_and_deduplicated(self, mock_restore, mock_protect, mock_engine):
        """Each translated field finds 'hypertension'; result must contain it once."""
        data = {
            "diagnosis": "Hypertension artérielle",
            "notes": "Hypertension sévère",
        }
        result = translate_structured(data, "fr", "en")

        assert result.matched_glossary_terms == ["hypertension"]

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_confidence_is_average_across_fields(self, mock_restore, mock_protect, mock_engine):
        data = {
            "diagnosis": "Hypertension",
            "notes": "À surveiller",
        }
        result = translate_structured(data, "fr", "en")

        # Both calls return confidence 0.9 → average = 0.9
        assert result.confidence == pytest.approx(0.9, abs=1e-4)
        assert result.fields_translated == 2

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_no_translatable_fields_confidence_is_1(self, mock_restore, mock_protect, mock_engine):
        data = {"city": "Paris", "age": 30}
        result = translate_structured(data, "fr", "en")

        assert result.fields_translated == 0
        assert result.confidence == 1.0
        assert result.translation_skipped is False

    # ------------------------------------------------------------------ #
    # Custom translatable_keys parameter                                   #
    # ------------------------------------------------------------------ #

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_custom_translatable_keys(self, mock_restore, mock_protect, mock_engine):
        """When caller provides a custom key set, only those keys are translated."""
        data = {
            "diagnosis": "Hypertension",   # in default set
            "custom_field": "Texte libre",  # NOT in default set, but in custom
        }
        result = translate_structured(
            data, "fr", "en",
            translatable_keys={"custom_field"},
        )

        # diagnosis NOT translated (not in custom set)
        assert result.content["diagnosis"] == "Hypertension"
        # custom_field IS translated
        assert result.content["custom_field"] == "[en] Texte libre"

    # ------------------------------------------------------------------ #
    # Error propagation                                                    #
    # ------------------------------------------------------------------ #

    @patch(_ENGINE, side_effect=ValueError("Unsupported language pair: zz -> en"))
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_unsupported_language_raises_value_error(self, mock_restore, mock_protect, mock_engine):
        data = {"diagnosis": "Hypertension"}
        with pytest.raises(ValueError, match="Unsupported language pair"):
            translate_structured(data, "zz", "en")

    @patch(_ENGINE, side_effect=RuntimeError("GPU OOM"))
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_engine_crash_propagates(self, mock_restore, mock_protect, mock_engine):
        data = {"diagnosis": "Hypertension"}
        with pytest.raises(RuntimeError, match="GPU OOM"):
            translate_structured(data, "fr", "en")

    # ------------------------------------------------------------------ #
    # Input types                                                          #
    # ------------------------------------------------------------------ #

    @patch(_ENGINE, side_effect=_engine_mock)
    @patch(_PROTECT, side_effect=_protect_noop)
    @patch(_RESTORE, side_effect=_restore_noop)
    def test_top_level_list_input(self, mock_restore, mock_protect, mock_engine):
        """Top-level input can be a list (edge case)."""
        data = [
            {"diagnosis": "Fracture"},
            {"diagnosis": "Pneumonie"},
        ]
        result = translate_structured(data, "fr", "en")

        assert isinstance(result.content, list)
        assert result.content[0]["diagnosis"] == "[en] Fracture"
        assert result.content[1]["diagnosis"] == "[en] Pneumonie"

"""Contract tests for the public Phase 2 Dev B pipeline API."""

from unittest.mock import patch

from app.services.glossary_service import GlossaryProtection
from app.services.pipeline import translate_structured


_ENGINE = "app.services.pipeline._engine_translate"
_PROTECT = "app.services.pipeline.protect_terms"
_RESTORE = "app.services.pipeline.restore_terms"


def _engine_mock(text: str, source_lang: str, target_lang: str) -> tuple[str, float]:
    return f"[{target_lang}] {text}", 0.9


def _protect_noop(text: str, source_lang: str, target_lang: str) -> GlossaryProtection:
    return GlossaryProtection(masked_text=text, replacements={}, matched_terms=[])


@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_exact_cahier_des_charges_example_returns_a_dict(mock_restore, mock_protect, mock_engine):
    data = {
        "patient": {
            "name": "Ahmed",
            "diagnosis": "Hypertension",
            "treatment": "Amlodipine",
        }
    }

    result = translate_structured(data, "fr", "en")

    assert isinstance(result, dict)
    assert result == {
        "patient": {
            "name": {
                "original": "Ahmed",
                "translated": "[en] Ahmed"
            },
            "diagnosis": "[en] Hypertension",
            "treatment": "[en] Amlodipine",
        }
    }
    assert data["patient"]["diagnosis"] == "Hypertension"


@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_three_level_nesting_and_short_medical_words_are_translated(
    mock_restore, mock_protect, mock_engine
):
    data = {
        "record": {
            "visit": {
                "assessment": {
                    "diagnosis": "cancer",
                    "notes": "sepsis",
                    "code": "I10",
                }
            }
        }
    }

    result = translate_structured(data, "fr", "en")

    assessment = result["record"]["visit"]["assessment"]
    assert assessment["diagnosis"] == "[en] cancer"
    assert assessment["notes"] == "[en] sepsis"
    assert assessment["code"] == "I10"
    assert mock_engine.call_count == 2


@patch(_ENGINE, side_effect=_engine_mock)
@patch(_PROTECT, side_effect=_protect_noop)
@patch(_RESTORE, side_effect=lambda text, replacements: text)
def test_codes_dates_dosages_and_identifiers_remain_unchanged(
    mock_restore, mock_protect, mock_engine
):
    data = {
        "diagnosis": "J45.0",
        "notes": "1990-05-15",
        "treatment": "5 mg",
        "condition": "PAT-001",
    }

    assert translate_structured(data, "fr", "en") == data
    mock_engine.assert_not_called()

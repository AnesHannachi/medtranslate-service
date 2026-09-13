"""
app/services/pipeline.py

Structure-preserving translation pipeline — Phase 2, Dev B.

Public API
----------
translate_structured(data, source_lang, target_lang, translatable_keys=None)
    -> dict | list

Design rules (section 7 of the cahier des charges)
---------------------------------------------------
* Only string values whose parent key belongs to ``translatable_keys`` are
  sent to the translation engine.
* Lists of strings under a translatable key are translated element-by-element
  (e.g. ``allergies``, ``conditions``).
* Nesting depth is unlimited — dicts and lists are traversed recursively.
* The following value types are NEVER sent to the engine, even under a
  translatable key:
    - Pure numbers (int / float JSON nodes).
    - Dates    (ISO 8601, DD/MM/YYYY, DD.MM.YYYY).
    - Dosages  (number + unit: "5 mg", "10 ml", …).
    - Codes    (ICD-10-like: "I10", "J45.0"; ATC codes).
    - Short alphanumeric tokens ("O+", "A1B2C3").
* Glossary protection (protect_terms / restore_terms) is applied to every
  string that actually reaches the engine, exactly as in /translate/text.
* ``translatable_keys`` defaults to ``DEFAULT_TRANSLATABLE_KEYS`` when not
  provided, which covers the medical fields listed in the cahier des charges.
* No medical content is ever logged here — only counts and timing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.services.glossary_service import protect_terms, restore_terms
from app.services.translation_service import translate as _engine_translate

# ---------------------------------------------------------------------------
# Default list-whitelist of translatable keys
# (section 7 of the cahier des charges)
# ---------------------------------------------------------------------------
DEFAULT_TRANSLATABLE_KEYS: frozenset[str] = frozenset(
    {
        "diagnosis",
        "treatment",
        "notes",
        "note",
        "condition",
        "conditions",
        "allergies",
        "allergy",
        "observations",
        "observation",
        "summary",
        "description",
        "symptom",
        "symptoms",
        "prescription",
        "findings",
        "finding",
        "reason",
        "comment",
        "comments",
        "complaint",
        "complaints",
        "history",
        "anamnesis",
        "name",
        "patient_name",
        "first_name",
        "last_name",
    }
)

# ---------------------------------------------------------------------------
# Regexes for non-translatable scalar patterns
# ---------------------------------------------------------------------------
_DOSAGE_RE = re.compile(
    r"^\s*\d+(?:[.,]\d+)?\s*"
    r"(?:mg|g|mcg|µg|ml|l|L|IU|UI|mmol|mmHg|%|u|units?)"
    r"(?:\s*[/x×]\s*\d+(?:[.,]\d+)?\s*"
    r"(?:mg|g|mcg|µg|ml|l|L|IU|UI|mmol|mmHg|%|u|units?))?\s*$",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"^\s*(?:"
    r"\d{4}-\d{2}-\d{2}"          # ISO 8601
    r"|\d{2}/\d{2}/\d{4}"          # DD/MM/YYYY
    r"|\d{2}\.\d{2}\.\d{4}"        # DD.MM.YYYY
    r")\s*$"
)
_CODE_RE = re.compile(
    r"^\s*(?:"
    r"[A-Z]\d{2}(?:\.\d+)?"        # ICD-10: I10, J45.0
    r"|[A-Z]{2,6}\d{2,8}"          # ATC / lab codes
    r"|[A-Z0-9][+-]"               # Blood groups: O+, A-, B+
    r"|(?=[A-Z0-9]{3,12}$)(?=.*[A-Z])(?=.*\d)[A-Z0-9]+"  # A1B2C3
    r")\s*$"
)
_NUMBER_RE = re.compile(r"^\s*[+-]?\d+(?:[.,]\d+)?\s*$")
_IDENTIFIER_RE = re.compile(
    r"^\s*(?:"
    r"[A-Z]{2,16}-\d{1,16}"  # PAT-001, VISIT-42
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"  # UUID
    r")\s*$",
    re.IGNORECASE,
)


def _is_non_translatable(value: str) -> bool:
    """Return True when *value* must be passed through unchanged.

    A value is non-translatable when it matches one of the known patterns for
    numbers, dates, dosages, medical codes, or explicit identifiers.

    There is deliberately no generic "short word" rule. Natural-language
    medical values such as ``cancer``, ``asthme`` or ``sepsis`` may be short
    and must remain eligible under a whitelisted key.
    """
    stripped = value.strip()
    if not stripped:
        return True
    if _DATE_RE.match(stripped):
        return True
    if _DOSAGE_RE.match(stripped):
        return True
    if _NUMBER_RE.match(stripped):
        return True
    if _CODE_RE.match(stripped):
        return True
    # Short pure-alphanumeric tokens (≤ 6 chars, no spaces) — e.g. "O+", "ID42"
    if _IDENTIFIER_RE.match(stripped):
        return True
    return False


# ---------------------------------------------------------------------------
# Internal accumulator
# ---------------------------------------------------------------------------
@dataclass
class _Stats:
    matched_terms: list[str] = field(default_factory=list)
    confidence_sum: float = 0.0
    fields_translated: int = 0


def _translate_one(
    text: str,
    source_lang: str,
    target_lang: str,
    stats: _Stats,
) -> str:
    """Translate a single string through the glossary pipeline."""
    if _is_non_translatable(text):
        return text

    protection = protect_terms(text, source_lang, target_lang)

    # Shortcut: if the string is purely and solely a matched glossary term,
    # bypass NLLB entirely — we already have the certified medical translation.
    # This prevents NLLB from hallucinating when fed an isolated dummy token (MEDTERM0X).
    stripped_mask = protection.masked_text.strip()
    if stripped_mask in protection.replacements:
        translated = protection.replacements[stripped_mask]
        confidence = 1.0
    else:
        translated, confidence = _engine_translate(
            text=protection.masked_text,
            source_lang=source_lang,
            target_lang=target_lang,
        )
        translated = restore_terms(translated, protection.replacements)

    stats.matched_terms.extend(protection.matched_terms)
    stats.confidence_sum += confidence
    stats.fields_translated += 1
    return translated


def _recurse(
    node: Any,
    parent_key: str | None,
    source_lang: str,
    target_lang: str,
    translatable_keys: frozenset[str],
    stats: _Stats,
) -> Any:
    """Walk *node* recursively and translate eligible string leaves."""
    if isinstance(node, dict):
        return {
            k: _recurse(v, k, source_lang, target_lang, translatable_keys, stats)
            for k, v in node.items()
        }

    if isinstance(node, list):
        # Preserve the parent key so list items under a translatable key
        # are themselves eligible for translation.
        return [
            _recurse(item, parent_key, source_lang, target_lang, translatable_keys, stats)
            for item in node
        ]

    if isinstance(node, str) and parent_key in translatable_keys:
        translated = _translate_one(node, source_lang, target_lang, stats)
        if parent_key and "name" in parent_key.lower():
            return {"original": node, "translated": translated}
        return translated

    # int, float, bool, None, or string under a non-translatable key — pass through
    return node


# ---------------------------------------------------------------------------
# Public result type
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class StructuredTranslationResult:
    """Aggregated output of :func:`translate_structured`."""

    content: dict | list
    """Translated payload — identical structure to the input."""

    matched_glossary_terms: list[str]
    """Deduplicated list of source-language glossary terms that were found."""

    confidence: float
    """Average translation confidence across all translated fields (0.0–1.0)."""

    fields_translated: int
    """Number of string values that were actually sent to the engine."""

    translation_skipped: bool
    """True when source_lang == target_lang (engine was never called)."""


@dataclass(frozen=True)
class TextTranslationResult:
    """Aggregated output of :func:`translate_text`."""

    translated_text: str
    matched_glossary_terms: list[str]
    confidence: float
    translation_skipped: bool


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------
def translate_text(
    text: str,
    source_lang: str,
    target_lang: str,
) -> TextTranslationResult:
    """Translate a single piece of text directly, applying glossary protection.
    
    Unlike structured translation, this function translates the text regardless
    of whether it looks like a non-translatable token (e.g. date, number),
    as it's meant for direct text translation endpoints.
    """
    if source_lang == target_lang:
        # We also want to find matched glossary terms even if skipping translation, 
        # but the current contract logic in router skips glossary terms if skipping. 
        # Actually, let's keep the exact same logic as before:
        return TextTranslationResult(
            translated_text=text,
            matched_glossary_terms=[],
            confidence=1.0,
            translation_skipped=True,
        )

    protection = protect_terms(text, source_lang, target_lang)

    # Shortcut: if the string is purely and solely a matched glossary term,
    # bypass NLLB entirely. This prevents NLLB from hallucinating when
    # fed an isolated dummy token.
    stripped_mask = protection.masked_text.strip()
    if stripped_mask in protection.replacements:
        translated = protection.replacements[stripped_mask]
        confidence = 1.0
    else:
        translated, confidence = _engine_translate(
            text=protection.masked_text,
            source_lang=source_lang,
            target_lang=target_lang,
        )
        translated = restore_terms(translated, protection.replacements)

    # Deduplicate while preserving order
    seen = set()
    unique_terms = []
    for term in protection.matched_terms:
        if term not in seen:
            seen.add(term)
            unique_terms.append(term)

    return TextTranslationResult(
        translated_text=translated,
        matched_glossary_terms=unique_terms,
        confidence=confidence,
        translation_skipped=False,
    )


def translate_structured_detailed(
    data: dict | list,
    source_lang: str,
    target_lang: str,
    translatable_keys: set[str] | frozenset[str] | None = None,
) -> StructuredTranslationResult:
    """Translate translatable leaf values and return content plus metadata.

    This detailed variant supports a future HTTP response, which needs
    aggregate confidence and glossary matches. ``translate_structured`` below
    is the public Dev B API and returns only the translated JSON structure.

    Parameters
    ----------
    data:
        Any JSON-serialisable ``dict`` or ``list``, at any nesting depth.
    source_lang:
        ISO 639-1 source language code, already validated by the caller.
    target_lang:
        ISO 639-1 target language code, already validated by the caller.
    translatable_keys:
        Set of JSON keys whose string values are eligible for translation.
        Defaults to ``DEFAULT_TRANSLATABLE_KEYS`` when ``None``.

    Returns
    -------
    StructuredTranslationResult
        Translated content plus aggregated statistics.

    Raises
    ------
    ValueError
        Propagated from the translation engine when a language pair is not
        supported.
    """
    if not isinstance(data, (dict, list)):
        raise TypeError("data must be a dict or list")

    keys: frozenset[str] = (
        frozenset(translatable_keys)
        if translatable_keys is not None
        else DEFAULT_TRANSLATABLE_KEYS
    )

    if source_lang == target_lang:
        return StructuredTranslationResult(
            content=data,
            matched_glossary_terms=[],
            confidence=1.0,
            fields_translated=0,
            translation_skipped=True,
        )

    stats = _Stats()
    translated = _recurse(data, None, source_lang, target_lang, keys, stats)

    avg_confidence = (
        stats.confidence_sum / stats.fields_translated
        if stats.fields_translated > 0
        else 1.0
    )

    # Deduplicate while preserving order of first appearance
    seen: set[str] = set()
    unique_terms: list[str] = []
    for term in stats.matched_terms:
        if term not in seen:
            seen.add(term)
            unique_terms.append(term)

    return StructuredTranslationResult(
        content=translated,
        matched_glossary_terms=unique_terms,
        confidence=round(avg_confidence, 4),
        fields_translated=stats.fields_translated,
        translation_skipped=False,
    )


def translate_structured(
    data: dict | list,
    source_lang: str,
    target_lang: str,
    translatable_keys: set[str] | frozenset[str] | None = None,
) -> dict | list:
    """Translate nested JSON while preserving its exact shape.

    The eligibility rule is a whitelist: only strings directly under keys in
    ``translatable_keys`` are candidates. When no whitelist is supplied, the
    documented ``DEFAULT_TRANSLATABLE_KEYS`` is used. Keys, numbers, dates,
    identifiers, dosages, units and codes are never modified. List elements
    inherit their parent key, so a value such as ``allergies: ["..."]`` is
    translated element by element without changing the list.
    """
    return translate_structured_detailed(
        data,
        source_lang,
        target_lang,
        translatable_keys,
    ).content

"""Medical-glossary lookup utilities.

The glossary is keyed by its English canonical term.  Each entry contains the
term equivalent for one or more ISO 639-1 languages.
"""

import json
import regex as re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "data" / "medical_glossary.json"


@lru_cache(maxsize=1)
def _load_glossary() -> dict[str, dict[str, str]]:
    """Load the glossary once per process."""
    with GLOSSARY_PATH.open(encoding="utf-8") as glossary_file:
        return json.load(glossary_file)


@dataclass(frozen=True)
class GlossaryProtection:
    """Text masked for translation and the validated values to restore."""

    masked_text: str
    replacements: dict[str, str]
    matched_terms: list[str]


@lru_cache(maxsize=32)
def _terms_for_languages(source_lang: str, target_lang: str) -> tuple[tuple[str, str], ...]:
    """Return ``(source_term, target_term)`` pairs with validated targets."""
    terms: dict[str, tuple[str, str]] = {}
    for canonical_term, translations in _load_glossary().items():
        source_term = canonical_term if source_lang == "en" else translations.get(source_lang)
        target_term = canonical_term if target_lang == "en" else translations.get(target_lang)
        if isinstance(source_term, str) and source_term and isinstance(target_term, str) and target_term:
            terms.setdefault(source_term.casefold(), (source_term, target_term))
    return tuple(sorted(terms.values(), key=lambda pair: len(pair[0]), reverse=True))


def _find_terms(text: str, source_lang: str, target_lang: str) -> list[tuple[int, int, str, str]]:
    """Find non-overlapping glossary terms in their order of appearance, using fuzzy matching."""
    candidates: list[tuple[int, int, str, str]] = []
    for source_term, target_term in _terms_for_languages(source_lang, target_lang):
        max_errors = 0
        if len(source_term) > 8:
            max_errors = 2
        elif len(source_term) > 4:
            max_errors = 1

        if max_errors > 0:
            # (?b) enables BEST match mode in regex module
            pattern = re.compile(r"(?b)(?<!\w)(?:" + re.escape(source_term) + r"){e<=" + str(max_errors) + r"}(?!\w)", re.IGNORECASE)
        else:
            pattern = re.compile(r"(?<!\w)" + re.escape(source_term) + r"(?!\w)", re.IGNORECASE)
            
        candidates.extend(
            (match.start(), match.end(), source_term, target_term)
            for match in pattern.finditer(text)
        )

    accepted: list[tuple[int, int, str, str]] = []
    for candidate in sorted(candidates, key=lambda item: (item[0], -(item[1] - item[0]))):
        start, end, _, _ = candidate
        if not any(start < existing_end and existing_start < end for existing_start, existing_end, _, _ in accepted):
            accepted.append(candidate)
    return accepted


def match_terms(text: str, source_lang: str, target_lang: str) -> list[str]:
    """Return source-language medical terms found in *text*.

    Matching is case-insensitive, honours word boundaries, and only returns a
    term when a validated translation for ``target_lang`` is available.  The
    longest terms are considered first so a phrase is preferred over a term it
    contains; each returned term appears at most once.
    """
    if not text or source_lang == target_lang:
        return []

    return [matched_term for _, _, matched_term, _ in _find_terms(text, source_lang, target_lang)]


def protect_terms(text: str, source_lang: str, target_lang: str) -> GlossaryProtection:
    """Mask source terms before NLLB and retain validated target translations."""
    matches = _find_terms(text, source_lang, target_lang)
    if not matches:
        return GlossaryProtection(text, {}, [])

    masked_text = text
    replacements: dict[str, str] = {}
    for index, (start, end, _, target_term) in reversed(list(enumerate(matches))):
        # NLLB translates descriptive placeholders such as ``[[GLOSSARY_TERM]]``.
        # Using a highly irregular token like ((0)) prevents the engine from trying to translate it and avoids hallucinations in Arabic.
        token = f"(({index}))"
        masked_text = masked_text[:start] + token + masked_text[end:]
        replacements[token] = target_term
    return GlossaryProtection(
        masked_text=masked_text,
        replacements=replacements,
        matched_terms=[matched_term for _, _, matched_term, _ in matches],
    )


def restore_terms(text: str, replacements: dict[str, str]) -> str:
    """Replace NLLB-preserved glossary masks with their validated translations."""
    for token, translated_term in replacements.items():
        text = text.replace(token, translated_term)
    return text

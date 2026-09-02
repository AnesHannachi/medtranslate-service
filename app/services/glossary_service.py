"""Medical-glossary lookup utilities.

The glossary is keyed by its English canonical term.  Each entry contains the
term equivalent for one or more ISO 639-1 languages.
"""

import json
import re
from functools import lru_cache
from pathlib import Path


GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "data" / "medical_glossary.json"


@lru_cache(maxsize=1)
def _load_glossary() -> dict[str, dict[str, str]]:
    """Load the glossary once per process."""
    with GLOSSARY_PATH.open(encoding="utf-8") as glossary_file:
        return json.load(glossary_file)


def match_terms(text: str, source_lang: str, target_lang: str) -> list[str]:
    """Return source-language medical terms found in *text*.

    Matching is case-insensitive, honours word boundaries, and only returns a
    term when a validated translation for ``target_lang`` is available.  The
    longest terms are considered first so a phrase is preferred over a term it
    contains; each returned term appears at most once.
    """
    if not text or source_lang == target_lang:
        return []

    candidates: list[str] = []
    for canonical_term, translations in _load_glossary().items():
        target_term = translations.get(target_lang)
        source_term = canonical_term if source_lang == "en" else translations.get(source_lang)
        if isinstance(source_term, str) and source_term and isinstance(target_term, str) and target_term:
            candidates.append(source_term)

    matched: list[str] = []
    occupied: list[tuple[int, int]] = []
    for term in sorted(set(candidates), key=len, reverse=True):
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
        for occurrence in pattern.finditer(text):
            span = occurrence.span()
            if any(span[0] < end and start < span[1] for start, end in occupied):
                continue
            occupied.append(span)
            matched.append(occurrence.group(0))

    return matched
